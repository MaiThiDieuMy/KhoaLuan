"""Isolated, reproducible agricultural corpus acquisition and evidence review.

No embeddings, provider calls, database writes, object uploads or publication.
The live snapshot subcommand must run in the configured backend environment;
offline runs explicitly retain the age and limitations of their input snapshot.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from functools import lru_cache
import importlib.metadata
import itertools
import json
from pathlib import Path
import platform
import re
import sys
from threading import Lock
import unicodedata
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

MANIFESTS = ("configs/rag_sources/agro_source_screening_batch01.json",
             "configs/rag_sources/agro_physiology_screening_batch02.json")
CROPS = {"cai_xanh": ("Brassica juncea", "cải xanh"),
         "xa_lach": ("Lactuca sativa", "xà lách"),
         "rau_muong": ("Ipomoea aquatica", "rau muống"),
         "ngo": ("Coriandrum sativum", "ngò rí"),
         "cai_cuc": ("Glebionis coronaria", "cải cúc")}
STAGES = ("GENERAL", "GERMINATION", "SEEDLING", "LEAF_DEVELOPMENT", "HARVEST", "REGROWTH", "REPRODUCTIVE_TRANSITION")
KINDS = ("OPTIMAL_RANGE", "EXPERIMENTAL_CONDITION", "EXPERIMENTAL_RESPONSE",
         "OBSERVED_ENVIRONMENT", "STRESS_THRESHOLD", "GROWTH_OBSERVATION", "CARE_RECOMMENDATION")
VARIABLES = ("air_temperature", "day_night_temperature", "heat_stress", "cold_stress",
             "leaf_temperature", "air_relative_humidity", "vpd", "leaf_relative_water_content",
             "tissue_water_content", "leaf_water_potential", "stomatal_conductance", "transpiration",
             "photosynthesis", "et0", "etc", "kc", "water_requirement", "water_deficit",
             "solar_radiation", "ppfd", "par", "dli", "photoperiod", "shading", "heavy_rainfall",
             "wind", "leaf_wetness_duration", "pest_disease", "germination_days", "true_leaf_days",
             "leaf_count", "plant_height", "leaf_area", "fresh_biomass", "dry_biomass",
             "harvest_age", "regrowth", "irrigation", "nutrition", "ipm", "harvest_practice",
             "germination_rate", "germination_time_t50", "mean_germination_time", "cutting_height")
PDF_LOCK = Lock()
WEATHER_DIRECT = {"air_temperature", "day_night_temperature", "air_relative_humidity", "wind",
                  "heavy_rainfall"}
PHYSIOLOGY = {"leaf_temperature", "leaf_relative_water_content", "tissue_water_content",
              "leaf_water_potential", "stomatal_conductance", "transpiration", "photosynthesis"}
GROWTH = {"germination_days", "true_leaf_days", "leaf_count", "plant_height", "leaf_area",
          "fresh_biomass", "dry_biomass", "harvest_age", "regrowth"}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode("utf-8")).hexdigest()


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(dump(r) + "\n" for r in rows), encoding="utf-8")


def table(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(k for row in rows for k in row)) or ["status", "reason"]
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: dump(v) if isinstance(v, (list, dict)) else v for k, v in row.items()})


@lru_cache(maxsize=1024)
def fold(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def canonical(url):
    p = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")
             and k not in {"articlesBySameAuthorPage", "fbclid"}]
    return urlunsplit(("https", p.netloc.lower().removeprefix("www."), p.path.rstrip("/"), urlencode(sorted(query)), ""))


def doi(text):
    hits = re.findall(r"10\.\d{4,9}/[^\s\"<>]+", text, flags=re.I)
    return hits[0].lower().rstrip(".,;)") if hits else None


def candidates(root):
    rows = []
    for name in MANIFESTS:
        manifest = read(root / name)
        for source in manifest["sources"]:
            rows.append({**source, "manifest_path": name,
                         "crop_ids": source.get("crop_ids") or [source["crop_id"]]})
    return rows


def is_pdf(raw):
    return b"%PDF-" in raw[:32]


def uncovered_html_runs(body,captured):
    """Recover visible DOM text left bare by malformed paragraph repairs.

    Tables keep their original structural extraction. Recovery runs address DOM
    text-node positions, and never include text already owned by a chosen block.
    """
    from bs4 import Comment,NavigableString,Tag
    covered={id(node) for tag in captured for node in tag.find_all(string=True)}
    captured_ids={id(tag) for tag in captured}
    headings=[];pending=[];start=None;last=None;result=[]
    def flush():
        nonlocal pending,start,last
        if pending:
            text=' '.join(pending)
            result.append({'kind':'html_text_run','heading_path':list(headings),'page_physical':None,'page_printed':None,
                'text':text,'locator':f'HTML uncovered visible DOM nodes {start}-{last}',
                'html_dom_start':start,'html_dom_end':last,'extraction_note':'Visible text outside captured paragraph/table/list/heading; source DOM order retained'})
        pending=[];start=None;last=None
    for index,node in enumerate(body.descendants):
        if isinstance(node,Tag):
            if re.fullmatch('h[1-6]',node.name):
                flush();depth=int(node.name[1]);headings=headings[:depth-1]+[node.get_text(' ',strip=True)]
            elif id(node) in captured_ids: flush()
            continue
        if not isinstance(node,NavigableString) or isinstance(node,Comment) or not str(node).strip(): continue
        if id(node) in covered or any(p.name in {'script','style','noscript','nav','header','footer'} for p in node.parents):
            flush();continue
        if start is None: start=index
        last=index;pending.append(str(node).strip())
    flush()
    return result


def parse_document(raw, url, include_tables=False):
    """Preserve exact extracted spans; offsets address a versioned text snapshot.

    Tables remain whole, with captions/notes in context. A table is never
    automatically assigned to a crop or converted to numeric measurements.
    """
    parts, metadata, links = [], {}, []
    if is_pdf(raw):
        import fitz
        with PDF_LOCK, fitz.open(stream=raw, filetype="pdf") as doc:
            metadata = {"pdf_metadata": doc.metadata, "physical_pages": len(doc), "format": "PDF"}
            for pi, page in enumerate(doc):
                text = page.get_text("text", sort=True)
                parts.append({"kind": "page", "page_physical": pi + 1, "page_printed": None,
                              "heading_path": [], "text": text, "locator": f"PDF physical page {pi + 1}"})
                # Physical extraction includes row/column geometry for review.
                try:
                    if not include_tables:
                        continue
                    for ti, tab in enumerate(page.find_tables().tables):
                        parts.append({"kind": "table", "page_physical": pi + 1, "page_printed": None,
                                      "heading_path": [], "text": dump(tab.extract()),
                                      "bbox": list(tab.bbox), "table_rows": tab.extract(),
                                      "locator": f"PDF physical page {pi + 1}, table {ti + 1}"})
                except Exception as error:
                    metadata.setdefault("table_extraction_warnings", []).append({"page": pi + 1, "error": str(error)})
    elif raw.lstrip().startswith(b"<?xml") or b"<article " in raw[:1000] and b"<article-meta" in raw[:10000]:
        from xml.etree import ElementTree as ET
        if b"<!ENTITY" in raw or len(raw) > 25 * 1024 * 1024:
            raise ValueError("Unsafe/oversized XML")
        tree = ET.fromstring(raw)
        title_node=tree.find('front/article-meta/title-group/article-title')
        title_text=' '.join(title_node.itertext()) if title_node is not None else ''
        metadata = {"format": "JATS_XML", "article_title": " ".join(title_text.split()),
                    "article_ids": [{"kind": a.get('pub-id-type'), "value": a.text} for a in tree.findall('.//article-id')],
                    "license": [' '.join(n.itertext()) for n in tree.findall('.//license')]}
        if title_text:
            parts.append({'kind':'article_title','heading_path':[],'text':title_text,
                          'locator':'JATS front/article-meta/title-group/article-title','page_physical':None,'page_printed':None})
        def walk(node, headings):
            if node.tag == "sec":
                title = node.find("title")
                headings = headings + ([" ".join(title.itertext())] if title is not None else [])
            if node.tag in {"p", "table-wrap", "fig"}:
                parts.append({"kind": node.tag, "heading_path": headings, "text": " ".join(node.itertext()),
                              "locator": "JATS " + str(node.get("id") or len(parts) + 1),
                              "page_physical": None, "page_printed": None,
                              'linked_asset_refs':[g.get('{http://www.w3.org/1999/xlink}href') for g in node.findall('.//graphic')
                                                   if g.get('{http://www.w3.org/1999/xlink}href')]})
                if node.tag=='p':
                    # Keep the old complete paragraph span stable. JATS permits
                    # floats nested inside it; retain separate original tables /
                    # captions too, rather than silently losing their structure.
                    # These overlap the parent paragraph and do not add studies.
                    for child in node:
                        if child.tag in {'fig','table-wrap'}:walk(child,headings)
                return
            for child in node:
                walk(child, headings)
        body = tree.find("body")
        if body is not None:
            walk(body, [])
        floats = tree.find("floats-group")
        if floats is not None:
            walk(floats, ["Tables and figures"])
        for part in parts:
            if part["kind"] == "table-wrap":
                node = next((n for n in tree.findall('.//table-wrap') if "JATS " + str(n.get('id')) == part['locator']), None)
                if node is not None:
                    part['table_rows'] = [[" ".join(c.itertext()).strip() for c in tr if c.tag in {'td', 'th'}] for tr in node.findall('.//tr')]
    else:
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup.select("script,style,noscript,nav,header,footer"):
            tag.decompose()
        # Older FAO HTML wraps tables in unclosed <p> tags. Preserve actual
        # tables instead of silently treating the entire chapter as one paragraph.
        for malformed in soup.find_all('p'):
            if malformed.find('table'):
                malformed.unwrap()
        for tag in soup.find_all("meta"):
            key = tag.get("name") or tag.get("property")
            if key and tag.get("content"):
                metadata.setdefault(key, []).append(tag["content"])
        metadata["format"] = "HTML"
        metadata["html_title"] = soup.title.get_text(" ", strip=True) if soup.title else None
        metadata["canonical_urls"] = [urljoin(url, a["href"]) for a in soup.select('link[rel="canonical"][href]')]
        links = [{"url": urljoin(url, a["href"]), "text": a.get_text(" ", strip=True)}
                 for a in soup.select("a[href]")]
        body = soup.select_one('#news-bodyhtml') or soup.find("article") or soup.find("main") or soup.body or soup
        if len(body.get_text(' ', strip=True)) < 500 and soup.body and len(soup.body.get_text(' ', strip=True)) > 1500:
            body = soup.body
        heading = [];captured=[]
        for tag in body.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "table", "figcaption", "li"]):
            if tag.find_parent(["table", "p"]) or tag.name == "li" and tag.find(["p", "h1", "h2", "h3", "table"]):
                continue
            text = tag.get_text(" ", strip=True)
            if not text:
                continue
            captured.append(tag)
            if re.match("h[1-6]", tag.name):
                depth = int(tag.name[1])
                heading = heading[:depth - 1] + [text]
            parts.append({"kind": "heading" if re.match("h[1-6]", tag.name) else tag.name,
                          "heading_path": list(heading), "page_physical": None, "page_printed": None,
                          "text": text, "locator": "HTML block " + str(len(parts) + 1),
                          "html_id": tag.get("id"),
                          **({"table_rows": [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                                             for tr in tag.find_all("tr")]} if tag.name == "table" else {})})
        recovered=uncovered_html_runs(body,captured)
        if recovered:
            order={id(tag):index for index,tag in enumerate(body.descendants)}
            for part,tag in zip(parts,captured): part['html_dom_start']=order[id(tag)]
            parts.extend(recovered);parts.sort(key=lambda part:part['html_dom_start'])
            metadata['recovered_visible_text_runs']=len(recovered)
            metadata['recovered_visible_text_chars']=sum(len(part['text']) for part in recovered)
        if not parts:
            parts.append({"kind": "unstructured", "heading_path": [], "text": body.get_text("\n", strip=True),
                          "page_physical": None, "page_printed": None, "locator": "HTML unstructured"})
    offset = 0
    for i, part in enumerate(parts):
        part.update(part_index=i, start_offset=offset, end_offset=offset + len(part["text"]))
        offset = part["end_offset"] + 2
    text = "\n\n".join(p["text"] for p in parts)
    metadata["normalized_text_hash"] = sha(fold(text))
    metadata["extraction_version"] = 2
    return {"metadata": metadata, "parts": parts, "text": text, "links": links}


def access_blocker(text):
    t = fold(text[:12000])
    if any(s in t for s in ("verify you are human", "checking your browser", "access denied", "captcha", "just a moment")):
        return "ACCESS_CHALLENGE"
    return None


def fetch_asset(url, cache):
    """Normal public HTTP only. No challenge solving or access-control bypass."""
    key = sha(url)
    receipt = cache / "requests" / (key + ".json")
    if receipt.exists():
        row = read(receipt)
        if row.get("raw_path") and sha(Path(row["raw_path"]).read_bytes()) != row["sha256"]:
            raise ValueError("Cached source checksum mismatch: " + url)
        return row
    row = {"requested_url": url, "attempted_at": now()}
    try:
        response = requests.get(url, timeout=(10, 40), headers={"User-Agent": "AgroWeatherResearch/1.0 (source verification)"})
        row.update(http_status=response.status_code, final_url=response.url,
                   content_type=response.headers.get("Content-Type"), bytes=len(response.content),
                   response_headers={k: response.headers[k] for k in ("Last-Modified", "ETag", "Content-Type") if k in response.headers})
        response.raise_for_status()
        raw = response.content
        digest = sha(raw)
        suffix = ".pdf" if is_pdf(raw) else ".xml" if raw.lstrip().startswith(b"<?xml") else ".html"
        target = cache / "raw" / (digest + suffix)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(raw)
        row.update(sha256=digest, raw_path=str(target.resolve()), fetched_at=now(), status="DOWNLOADED")
        parsed = parse_document(raw, response.url)
        blocker = access_blocker(parsed["text"])
        row.update(parsed_path=str((cache / "parsed" / (digest + ".json")).resolve()),
                   extracted_chars=len(parsed["text"]), blocker=blocker)
        if blocker:
            row["status"] = "HOLD_ACCESS_CHALLENGE"
        write(row["parsed_path"], parsed)
    except Exception as error:
        row.update(status="FAILED", blocker=type(error).__name__ + ": " + str(error))
    write(receipt, row)
    return row


def fetch_bundle(url,cache,max_bytes=50*1024*1024):
    """Bounded normal HTTPS acquisition of an author supplement ZIP.

    Do not interpret archive bytes as HTML or execute/extract archive members.
    The caller must validate article identity, member paths and reuse scope.
    """
    return fetch_binary(url,cache,max_bytes,'zip')


def fetch_linked_image(url,cache,max_bytes=15*1024*1024):
    """Acquire an explicitly linked original raster figure, without parsing HTML."""
    return fetch_binary(url,cache,max_bytes,'image')


def fetch_binary(url,cache,max_bytes,kind):
    if kind not in {'zip','image'}: raise ValueError('Unsupported binary acquisition kind')
    receipt=cache/'requests'/(sha(url+(':'+kind if kind=='image' else ':binary_bundle'))+'.json')
    if receipt.exists():
        row=read(receipt)
        if row.get('raw_path') and sha(Path(row['raw_path']).read_bytes())!=row['sha256']:
            raise ValueError('Bundle cache checksum mismatch')
        return row
    row={'requested_url':url,'attempted_at':now(),'transport':'normal verified HTTPS GET; no challenge bypass'}
    try:
        with requests.get(url,timeout=(10,40),stream=True,headers={'User-Agent':'AgroWeatherResearch/1.0 (source verification)'}) as response:
            row.update(http_status=response.status_code,final_url=response.url,content_type=response.headers.get('Content-Type'))
            response.raise_for_status();blocks=[];size=0
            for block in response.iter_content(1024*1024):
                size+=len(block)
                if size>max_bytes: raise ValueError('Supplement exceeds bounded acquisition size')
                blocks.append(block)
            raw=b''.join(blocks)
        import io,zipfile
        suffix='.zip';status='DOWNLOADED_BUNDLE_REVIEW_REQUIRED'
        if kind=='zip':
            if not zipfile.is_zipfile(io.BytesIO(raw)): raise ValueError('Response is not a ZIP bundle')
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members=archive.infolist()
                if len(members)>250 or sum(m.file_size for m in members)>200*1024*1024:
                    raise ValueError('Oversized supplementary archive members')
                if any(m.filename.replace('\\','/').startswith('/') or re.match(r'^[A-Za-z]:',m.filename)
                       or '..' in m.filename.replace('\\','/').split('/') for m in members):
                    raise ValueError('Unsafe supplementary archive paths')
                row['members']=[{'name':m.filename,'bytes':m.file_size,'compressed_bytes':m.compress_size} for m in members]
        else:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as original:
                if original.format not in {'PNG','JPEG'} or original.width*original.height>20000000: raise ValueError('Unsupported/oversized original raster')
                suffix='.png' if original.format=='PNG' else '.jpg';row.update(width=original.width,height=original.height)
                original.verify()
            status='DOWNLOADED_ORIGINAL_IMAGE_REVIEW_REQUIRED'
        hash_=sha(raw);path=cache/'raw'/(hash_+suffix);path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists(): path.write_bytes(raw)
        row.update(status=status,bytes=len(raw),sha256=hash_,raw_path=str(path.resolve()),fetched_at=now())
    except Exception as error: row.update(status='FAILED',blocker=type(error).__name__+': '+str(error))
    write(receipt,row);return row


def acquire(root, cache):
    cache.mkdir(parents=True, exist_ok=True)
    rows = candidates(root)

    def task(source):
        asset = fetch_asset(source["url"], cache)
        assets = [{**asset, "role": "manifest_url"}]
        if asset.get("parsed_path") and asset["status"] == "DOWNLOADED" and not asset["raw_path"].endswith(".pdf"):
            parsed = read(asset["parsed_path"])
            urls = []
            # Publisher-provided fulltext links only, never guessed endpoints.
            for key in ("citation_pdf_url", "eprints.document_url"):
                urls.extend(parsed["metadata"].get(key, []))
            for link in parsed["links"]:
                if re.search(r"\b(pdf|full text|fulltext|toan van|download)\b", fold(link["text"])) and (
                        ".pdf" in link["url"].lower() or "/download/" in link["url"] or "/_pdf" in link["url"]):
                    urls.append(link["url"])
            for url in list(dict.fromkeys(urls))[:2]:
                assets.append({**fetch_asset(urljoin(source["url"], url), cache), "role": "linked_fulltext"})
        result = {"candidate_id": source["candidate_id"], "assets": assets}
        write(cache / "candidates" / (source["candidate_id"] + ".json"), result)
        print(source["candidate_id"], [(a["status"], a.get("bytes")) for a in assets], flush=True)
        return result

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(task, rows))
    write(cache / "acquisition.json", results)
    return results


def recover(root, cache, recovery_path, snapshot=None):
    """Try explicitly discovered public alternate representations; retain failures.

    Historical bytes are labeled as historical, never a fresh download.
    This is a same-document representation crosswalk, not a new registry.
    """
    recovery = read(recovery_path)
    historical = read(snapshot / "tables.json") if snapshot else {}
    for source in candidates(root):
        cid = source["candidate_id"]
        path = cache / "candidates" / (cid + ".json")
        result = read(path)
        for asset in result["assets"]:
            if asset.get("raw_path") and asset.get("parsed_path"):
                raw = Path(asset["raw_path"]).read_bytes()
                if read(asset["parsed_path"])["metadata"].get("extraction_version") != 2:
                    write(asset["parsed_path"], parse_document(raw, asset["final_url"]))
        existing = {a["requested_url"] for a in result["assets"]}
        for alternate in recovery.get(cid, []):
            if alternate["url"] not in existing:
                result["assets"].append({**fetch_asset(alternate["url"], cache), "role": "verified_public_alternate",
                                         "discovery_provenance": alternate["discovered_from"]})
        # Archived versions may fill failed acquisitions only with explicit date.
        if not any(a["status"] == "DOWNLOADED" for a in result["assets"]) and snapshot:
            sids = {s["source_id"] for s in historical["agro_sources"] if canonical(s["canonical_url"]) == canonical(source["url"])}
            for version in historical["agro_source_versions"]:
                if version["source_id"] not in sids:
                    continue
                raw_path = next((snapshot / "raw").glob(version["content_hash"] + ".*"), None)
                if raw_path and sha(raw_path.read_bytes()) == version["content_hash"]:
                    parsed_path = cache / "parsed" / (version["content_hash"] + ".json")
                    write(parsed_path, parse_document(raw_path.read_bytes(), source["url"]))
                    result["assets"].append({"requested_url": source["url"], "final_url": source["url"],
                        "status": "DOWNLOADED", "role": "HISTORICAL_VERIFIED_SNAPSHOT", "fetched_at": version["acquired_at"],
                        "sha256": version["content_hash"], "raw_path": str(raw_path.resolve()),
                        "parsed_path": str(parsed_path.resolve()), "bytes": raw_path.stat().st_size,
                        "original_source_version_id": version["source_version_id"], "fresh_download": False,
                        "blocker": "Fresh acquisition failed; historical original retained"})
                    break
        write(path, result)
        print(cid, [(a["role"], a["status"]) for a in result["assets"]], flush=True)


def snapshot_live(root, cache):
    """Read-only transaction and read-only S3/Qdrant APIs; backend env required."""
    sys.path.insert(0, str(root / "backend"))
    from sqlalchemy import select, text
    from app.core.database import SessionLocal
    from app.core.config import get_settings
    from app import models
    from app.services.object_store import ObjectStore
    from qdrant_client import QdrantClient
    names = ("AgroSource", "AgroSourceVersion", "AgroEvidence", "AgroFact", "CropProfile",
             "CropGrowthStage", "CropEnvironmentRequirement", "CropCarePractice", "AgroIngestRun")
    cache.mkdir(parents=True, exist_ok=False)
    tables = {}
    with SessionLocal() as session:
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        for name in names:
            model = getattr(models, name)
            tables[model.__tablename__] = sorted([dict(r) for r in session.execute(select(model.__table__)).mappings()], key=dump)
        session.rollback()
    write(cache / "tables.json", tables)
    store, settings = ObjectStore(), get_settings()
    objects = []
    for version in tables["agro_source_versions"]:
        raw = store.get_bytes(version["object_path"])
        digest = sha(raw)
        path = cache / "raw" / (digest + (".pdf" if is_pdf(raw) else ".html"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        objects.append({"source_version_id": version["source_version_id"], "sha256": digest,
                        "hash_match": digest == version["content_hash"], "path": str(path)})
    client = QdrantClient(url=settings.qdrant_url, timeout=30)
    collections, points = {}, []
    for c in client.get_collections().collections:
        collections[c.name] = client.get_collection(c.name).model_dump(mode="json")
        if c.name == settings.rag_v2_collection:
            offset = None
            while True:
                batch, offset = client.scroll(c.name, limit=256, offset=offset, with_vectors=True, with_payload=True)
                points.extend(p.model_dump(mode="json") for p in batch)
                if offset is None:
                    break
    write(cache / "active_qdrant_points.json", points)
    write(cache / "snapshot_receipt.json", {"status": "LIVE_READ_ONLY", "captured_at": now(),
          "tables_sha256": sha((cache / "tables.json").read_bytes()), "objects": objects,
          "collections": collections, "release_id": settings.rag_v2_release_id})


@lru_cache(maxsize=150)
def ngrams(text, n=7):
    words = fold(text).split()
    return {" ".join(words[i:i+n]) for i in range(max(0, len(words) - n + 1))}


def similarity(a, b):
    aa, bb = ngrams(a), ngrams(b)
    return len(aa & bb) / min(len(aa), len(bb)) if aa and bb else 0.0


def metadata_doi(source):
    md = source.get("metadata") or source.get("source_metadata") or {}
    direct = md.get("citation_doi", [])
    return (direct[0] if isinstance(direct, list) and direct else direct) or doi(dump(md))


def base_snapshots(snapshot):
    tables = read(snapshot / "tables.json")
    docs, by_hash = {}, {}
    for version in tables["agro_source_versions"]:
        raw = next((snapshot / "raw").glob(version["content_hash"] + ".*"), None)
        if raw:
            content = raw.read_bytes()
            if sha(content) == version["content_hash"]:
                if version['content_hash'] not in by_hash:
                    # Baseline audit needs reproducible text, not a second
                    # expensive structural/table analysis of every old document.
                    if is_pdf(content):
                        import fitz
                        with PDF_LOCK, fitz.open(stream=content, filetype='pdf') as pdf:
                            text = '\n\n'.join(page.get_text('text') for page in pdf)
                    else:
                        soup = BeautifulSoup(content, 'html.parser')
                        for tag in soup(['script', 'style', 'noscript']):
                            tag.decompose()
                        text = soup.get_text('\n')
                    by_hash[version['content_hash']] = {'text': text,
                        'metadata': {'normalized_text_hash': sha(fold(text))}, 'raw_path': str(raw.resolve())}
                docs[version['source_version_id']] = by_hash[version['content_hash']]
                print('BASELINE', version['source_version_id'], 'HASH_VERIFIED', flush=True)
    return tables, docs


def exact_span(text, excerpt):
    start = text.find(excerpt)
    if start < 0 or text.find(excerpt, start + 1) >= 0:
        raise ValueError("Evidence anchor missing or ambiguous; select an exact unique span")
    return start, start + len(excerpt)


def select_asset(source, assets):
    good = [a for a in assets if a["status"] == "DOWNLOADED" and a.get("parsed_path")]
    verified = []
    title_words = set(re.findall(r"\w+", fold(source["title"]))) - {"the", "of", "and", "in", "a", "for"}
    for asset in good:
        doc = read(asset["parsed_path"])
        lead = fold(doc["text"][:7000])
        score = len(title_words & set(re.findall(r"\w+", lead))) / max(1, len(title_words))
        same_doi = bool(source.get("doi") and source["doi"].lower() in lead)
        if asset["role"] != "manifest_url" and not (score >= .55 or same_doi):
            asset["identity_disposition"] = "REJECT_LINKED_DOCUMENT_IDENTITY_MISMATCH"
            continue
        asset["identity_disposition"] = "MANIFEST_URL_REVIEW" if asset["role"] == "manifest_url" else "TITLE_OR_DOI_MATCH"
        # Prefer real fulltext HTML with methods/results over attachments.
        has_body = any("method" in fold(p["text"]) or "materials" in fold(p["text"]) for p in doc["parts"] if p["kind"] == "heading")
        rank = 3 if doc["metadata"]["format"] == "HTML" and has_body and len(doc["text"]) > 18000 else 2 if doc["metadata"]["format"] == "PDF" else 1
        verified.append((rank, asset))
    return max(verified, key=lambda x: x[0])[1] if verified else None


def verify_annotation(annotation, doc, source, allowed_variables=None, allowed_kinds=None):
    """Fail closed: only explicit reviewed exact spans become candidate facts."""
    part = doc["parts"][annotation["part_index"]]
    quote = annotation["quote"]
    start, end = exact_span(part["text"], quote)
    if annotation["crop_id"] not in source["crop_ids"]:
        correction = annotation.get('verified_crop_correction') or {}
        if not (annotation['crop_id'] in CROPS and correction.get('actual_crop_id') == annotation['crop_id']
                and correction.get('identity_quote') and correction['identity_quote'] in doc['text']
                and correction.get('disposition') == 'MANIFEST_CROP_MISMATCH_RESEARCH_HOLD'):
            raise ValueError("Crop outside manifest scope without an original-text identity correction")
    if annotation["growth_stage"] not in STAGES or annotation["knowledge_type"] not in (allowed_kinds or KINDS):
        raise ValueError("Invalid explicit knowledge classification")
    for measurement in annotation["measurements"]:
        if measurement["variable"] not in (allowed_variables or VARIABLES):
            raise ValueError("Unrecognized variable")
        if measurement.get("value") is not None and not measurement.get("unit"):
            raise ValueError("Quantitative measurement requires a unit")
        if measurement.get("value") is not None and not measurement.get("value_source_text"):
            raise ValueError("Quantitative measurement requires its exact source value text")
        if measurement.get("value_source_text") and measurement["value_source_text"] not in quote:
            raise ValueError("Value source text is absent from evidence quote")
        numeric_values = measurement.get("value")
        if numeric_values is not None:
            numeric_values = numeric_values if isinstance(numeric_values, list) else [numeric_values]
            for value in numeric_values:
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise ValueError("Quantitative values must be source-grounded numbers")
                variants = {str(value), f"{value:g}", f"{value:.1f}", f"{value:.2f}", f"{value:.3f}"}
                variants |= {s.replace('.', ',') for s in variants}
                if measurement.get('number_locale') == 'vi-VN' and float(value).is_integer():
                    variants.add(f'{int(value):,}'.replace(',', '.'))
                if not any(re.search(r"(?<![\d.,])" + re.escape(v) + r"(?!\d|[.,]\d)", quote) for v in variants):
                    raise ValueError(f"Quantitative value {value} is not present in exact evidence quote")
    context = [doc["parts"][i] for i in annotation.get("context_part_indices", [])]
    # Source context and study design are retained even when a field is absent.
    design = {k: annotation.get(k) for k in (
        "cultivar", "production_system", "geographic_location", "experimental_environment",
        "age_basis", "control_group", "treatment_group", "independent_variable", "controlled_variables",
        "exposure_duration", "measurement_time", "sample_size", "outcomes", "statistical_significance")}
    evidence_id = "candidate-e-" + sha(source["candidate_id"] + annotation["crop_id"] + quote)[:20]
    return {**annotation, **design, "evidence_id": evidence_id,
            "design_source_context": [{"part_index": p["part_index"], "locator": p["locator"],
                                       "heading_path": p["heading_path"], "text": p["text"]} for p in context],
            "locator": {"part_index": part["part_index"], "source_locator": part["locator"],
                        "page_physical": part.get("page_physical"), "page_printed": annotation.get("page_printed"),
                        "heading_path": part["heading_path"], "span_start": start, "span_end": end,
                        "snapshot_start": part["start_offset"] + start, "snapshot_end": part["start_offset"] + end},
            "snapshot_match": True, "extraction_method": "exact reviewed span in versioned structured extraction",
            "review_status": "REVIEW_REQUIRED", "runtime_eligible": False,
            "weather_use": "RESEARCH_ONLY", "establishes_stage_interval": False}


def build(root, snapshot, cache, out, annotations_path, offline_reason):
    executing_code_sha256 = sha(Path(__file__).read_bytes())
    if out.exists():
        raise FileExistsError("Use a fresh report directory; do not overwrite a completed run")
    out.mkdir(parents=True)
    sources = candidates(root)
    source_by_id = {s["candidate_id"]: s for s in sources}
    tables, base_docs = base_snapshots(snapshot)
    archival_receipt_path = root / "reports/rag_audit/runs/audit_20261122_v3/baseline_counts.json"
    archival_receipt = read(archival_receipt_path) if archival_receipt_path.exists() and not (snapshot / "snapshot_receipt.json").exists() else None
    archival_checks = []
    if archival_receipt:
        for name, values in tables.items():
            expected = archival_receipt["tables"][name]
            archival_checks.append({"table": name, "rows": len(values), "sha256": sha(dump(values)),
                                   "matches_archived_receipt": len(values) == expected["count"] and sha(dump(values)) == expected["sha256"]})
        if not all(r["matches_archived_receipt"] for r in archival_checks):
            raise ValueError("Historical tables differ from archived receipt; inspect before reporting")
        write(out / "archived_service_receipt.json", {"inventory_origin": "HISTORICAL_NOT_LIVE",
              "captured_at": archival_receipt["utc"], "release_id": archival_receipt["release_id"],
              "qdrant_collections": archival_receipt["qdrant"], "table_checks": archival_checks,
              "active_points_sha256": sha((snapshot / "active_qdrant_points.json").read_bytes())})
    live_receipt = read(snapshot / "snapshot_receipt.json") if (snapshot / "snapshot_receipt.json").exists() else None
    snapshot_mode = "LIVE_READ_ONLY" if live_receipt else "HISTORICAL_SNAPSHOT_ONLY"
    if not live_receipt and not offline_reason:
        raise ValueError("Historical snapshot requires an explicit live-access blocker")
    for filename, name in (("source_inventory.csv", "agro_sources"), ("source_versions_inventory.csv", "agro_source_versions"),
                           ("evidence_inventory.csv", "agro_evidence"), ("facts_inventory.csv", "agro_facts")):
        table(out / filename, [{**r, "inventory_origin": snapshot_mode} for r in tables[name]])
        jsonl(out / (name + ".jsonl"), tables[name])
    for name in ("crop_growth_stages", "crop_environment_requirements", "crop_care_practices"):
        table(out / (name + "_baseline.csv"), tables[name])
    baseline = {s["source_id"]: s for s in tables["agro_sources"]}
    versions = {v["source_version_id"]: v for v in tables["agro_source_versions"]}
    acquisition, docs, dedup = [], {}, []
    source_groups = {}
    # Existing registry has one row per crop/system. Group documents by URL,
    # then merge exact hashes/DOIs without ever changing registry rows.
    for sid, source in baseline.items():
        source_groups[sid] = "document-" + sha(canonical(source["canonical_url"]))[:16]
    for a, b in itertools.combinations(tables["agro_source_versions"], 2):
        if a["content_hash"] == b["content_hash"]:
            ga, gb = source_groups[a["source_id"]], source_groups[b["source_id"]]
            merged = min(ga, gb)
            source_groups = {k: merged if v in (ga, gb) else v for k, v in source_groups.items()}
    annotation_rows = read(annotations_path) if annotations_path and annotations_path.exists() else []
    all_sections = []
    for source in sources:
        cid = source["candidate_id"]
        result = read(cache / "candidates" / (cid + ".json"))
        assets = result["assets"]
        for asset in assets:
            if asset.get('sha256') and sha(Path(asset['raw_path']).read_bytes()) != asset['sha256']:
                raise ValueError('Candidate original snapshot checksum mismatch: ' + cid)
        selected = select_asset(source, assets)
        doc = read(selected["parsed_path"]) if selected else None
        if doc:
            docs[cid] = {**doc, "asset": selected}
        matched = set()
        for sid, existing in baseline.items():
            reasons = []
            if canonical(existing["canonical_url"]) == canonical(source["url"]):
                reasons.append("CANONICAL_URL")
            if doc and canonical(existing["canonical_url"]) in {canonical(u) for u in doc["metadata"].get("canonical_urls", [])}:
                reasons.append("PUBLISHER_CANONICAL_URL")
            candidate_doi = source.get("doi") or (metadata_doi(doc) if doc else None)
            existing_doi = metadata_doi(existing)
            if candidate_doi and existing_doi and candidate_doi.lower() == existing_doi.lower():
                reasons.append("DOI")
            for vid, old in base_docs.items():
                if versions[vid]["source_id"] != sid or not doc:
                    continue
                if selected["sha256"] == versions[vid]["content_hash"]:
                    reasons.append("FILE_SHA256")
                if doc["metadata"]["normalized_text_hash"] == old["metadata"]["normalized_text_hash"]:
                    reasons.append("NORMALIZED_TEXT_HASH")
                score = similarity(doc["text"], old["text"])
                if score >= 0.55:
                    dedup.append({"candidate_id": cid, "compared_to": sid, "check": "NEAR_DUPLICATE_7GRAM_CONTAINMENT",
                                  "score": round(score, 5), "decision": "REVIEW_LINEAGE_NOT_INDEPENDENT", "detail": vid})
            title_score = SequenceMatcher(None, fold(source["title"]), fold(existing["title"])).ratio()
            if title_score >= 0.8:
                dedup.append({"candidate_id": cid, "compared_to": sid, "check": "TITLE_AUTHOR_YEAR",
                              "score": round(title_score, 5), "decision": "MATCH" if reasons else "HOLD_METADATA_REVIEW",
                              "detail": "Title similarity only; authors/year absent are NOT_AVAILABLE, never invented"})
            if reasons:
                matched.add(sid)
                dedup.append({"candidate_id": cid, "compared_to": sid, "check": "|".join(sorted(set(reasons))),
                              "score": 1.0, "decision": "REUSE_EXISTING_SOURCE", "detail": "Preserve per-crop registry IDs"})
        group = min((source_groups[sid] for sid in matched), default="document-" + sha(source.get("doi") or canonical(source["url"]))[:16])
        source_groups[cid] = group
        if not matched:
            dedup.append({"candidate_id": cid, "compared_to": None, "check": "URL_DOI_TITLE_SHA256_TEXT_NEAR_DUPLICATE",
                          "score": None, "decision": "CANDIDATE_DOCUMENT_ONLY", "detail": "No active registry insert; author/year and citation lineage may require review"})
        for asset in assets:
            acquisition.append({"candidate_id": cid, **asset, "matched_source_ids": sorted(matched),
                                "document_group": group, "manifest_title": source["title"],
                                "doi_manifest": source.get("doi"),
                                "metadata_extracted": read(asset['parsed_path'])['metadata'] if asset.get('parsed_path') else None,
                                "rights_status": "REVIEW_BEFORE_REUSE", "live_inventory_status": snapshot_mode})
        if doc:
            for part in doc["parts"]:
                all_sections.append({"candidate_id": cid, "raw_sha256": selected["sha256"], **part,
                                     "retrieval_eligible": False, "selection_status": "UNREVIEWED_OR_OUT_OF_SCOPE",
                                     "manifest_selection_instructions": source["sections"]})
        print("DEDUP", cid, "existing_source_matches", len(matched), flush=True)
    for sa, sb in itertools.combinations(sources, 2):
        a, b = docs.get(sa["candidate_id"]), docs.get(sb["candidate_id"])
        if not a or not b:
            continue
        score = similarity(a["text"], b["text"])
        same_doi = (sa.get("doi") or metadata_doi(a)) and (sa.get("doi") or metadata_doi(a)) == (sb.get("doi") or metadata_doi(b))
        same_hash = a["asset"]["sha256"] == b["asset"]["sha256"]
        if score >= 0.45 or same_doi or same_hash or {sa["candidate_id"], sb["candidate_id"]} in ({"S02", "S04"}, {"S07", "S08"}):
            # Suspected derivative sources share a conservative independence
            # group until citation-lineage review can establish otherwise.
            ga, gb = source_groups[sa["candidate_id"]], source_groups[sb["candidate_id"]]
            merged = min(ga, gb)
            source_groups = {k: merged if v in (ga, gb) else v for k, v in source_groups.items()}
            dedup.append({"candidate_id": sa["candidate_id"], "compared_to": sb["candidate_id"],
                          "check": "CROSS_BATCH_LINEAGE_SHA_DOI_TEXT", "score": round(score, 5),
                          "decision": "COUNT_AS_ONE_LINEAGE_PENDING_REVIEW",
                          "detail": "Near duplicates/screening flags S02-S04 or shared PROSEA-PROTA descriptions; no independent confirmation claimed"})
    evidence_by_id, facts, selected_keys = {}, [], set()
    for ann in annotation_rows:
        cid = ann["candidate_id"]
        source, doc = source_by_id[cid], docs[cid]
        if ann.get("asset_sha256") and ann["asset_sha256"] != doc["asset"]["sha256"]:
            alternate = next(a for a in read(cache / "candidates" / (cid + ".json"))["assets"]
                             if a.get("sha256") == ann["asset_sha256"] and a["status"] == "DOWNLOADED")
            doc = {**read(alternate["parsed_path"]), "asset": alternate}
            if (cid, alternate["sha256"]) not in {(s["candidate_id"], s["raw_sha256"]) for s in all_sections}:
                all_sections.extend({"candidate_id": cid, "raw_sha256": alternate["sha256"], **p,
                                     "retrieval_eligible": False, "selection_status": "UNREVIEWED_OR_OUT_OF_SCOPE",
                                     "manifest_selection_instructions": source["sections"]} for p in doc["parts"])
        ev = verify_annotation(ann, doc, source)
        asset = doc["asset"]
        matching = sorted({r["compared_to"] for r in dedup if r["candidate_id"] == cid and r["decision"] == "REUSE_EXISTING_SOURCE"})
        # A content-addressed research version is explicitly separate from DB IDs.
        ev.update(source_id=matching[0] if len(matching) == 1 else source_groups[cid],
                  matched_source_ids=matching, source_version_id="candidate-version-" + asset["sha256"],
                  raw_sha256=asset["sha256"], source_url=source["url"], document_group=source_groups[cid],
                  original_title=source["title"], source_metadata=doc["metadata"],
                  source_verification="EXACT_LOCAL_SNAPSHOT", rights_status="REVIEW_BEFORE_REUSE")
        existing_matches = [e["evidence_id"] for e in tables["agro_evidence"]
                            if e["crop_id"] == ev["crop_id"] and fold(e["statement"]) == fold(ev["quote"])]
        ev["existing_evidence_ids"] = existing_matches
        ev["disposition"] = "EXISTING_EVIDENCE_REEXTRACTED" if existing_matches else "NEW_EXACT_SPAN_SEMANTIC_OVERLAP_REVIEW_REQUIRED"
        assertion = {"growth_stage": ev["growth_stage"], "knowledge_type": ev["knowledge_type"],
                     "measurements": ev["measurements"], "conflict_note": ev.get("conflict_note")}
        if ev["evidence_id"] not in evidence_by_id:
            evidence_by_id[ev["evidence_id"]] = {**ev, "reviewed_assertions": []}
        evidence_by_id[ev["evidence_id"]]["reviewed_assertions"].append(assertion)
        selected_keys.add((cid, asset["sha256"], ann["part_index"]))
        for mi, measurement in enumerate(ann["measurements"]):
            fact = {**ev, **measurement, "fact_id": "candidate-f-" + sha(ev["evidence_id"] + ev["growth_stage"] + ev["knowledge_type"] + dump(measurement))[:20],
                    "quantitative_value": measurement.get("value"), "unit": measurement.get("unit"),
                    "fact_status": "CANDIDATE_RESEARCH_ONLY"}
            facts.append(fact)
    evidence = list(evidence_by_id.values())
    if len({f["fact_id"] for f in facts}) != len(facts):
        raise ValueError("Duplicate candidate facts; resolve repeated annotations before export")
    for section in all_sections:
        if (section["candidate_id"], section["raw_sha256"], section["part_index"]) in selected_keys:
            section["selection_status"] = "SELECTED_EXACT_SPANS_IN_CANDIDATE_EVIDENCE"
    # Check every historical evidence against the historical original bytes.
    qc = []
    for ev in tables["agro_evidence"]:
        doc = base_docs.get(ev["source_version_id"])
        exact = bool(doc and ev["statement"] in doc["text"])
        normalized = bool(doc and fold(ev["statement"]) in fold(doc["text"]))
        qc.append({"evidence_id": ev["evidence_id"], "source_version_id": ev["source_version_id"],
                   "crop_id": ev["crop_id"], "has_locator": bool(ev["locator"]),
                   "original_hash_verified": bool(doc), "exact_text_match": exact,
                   "normalized_text_match": normalized,
                   "status": "EXACT" if exact else "NORMALIZED_ONLY_REVIEW" if normalized else "HOLD_NOT_MATCHED"})
    table(out / "baseline_evidence_qc.csv", qc)
    jsonl(out / "document_sections.jsonl", all_sections)
    jsonl(out / "candidate_evidence.jsonl", evidence)
    jsonl(out / "candidate_facts.jsonl", facts)
    table(out / "candidate_evidence_inventory.csv", evidence)
    table(out / "source_acquisition_results.csv", acquisition)
    candidate_versions = []
    for asset in acquisition:
        if not asset.get('sha256'):
            continue
        md = asset.get('metadata_extracted') or {}
        parsed = read(asset['parsed_path']) if asset.get('parsed_path') else {}
        candidate_versions.append({"candidate_id": asset['candidate_id'],
            "source_version_id": 'candidate-version-' + asset['sha256'], 'raw_sha256': asset['sha256'],
            'url': asset['requested_url'], 'final_url': asset.get('final_url'), 'downloaded_at': asset.get('fetched_at'),
            'raw_path': asset.get('raw_path'), 'representation_role': asset['role'],
            'doi': asset.get('doi_manifest') or metadata_doi(parsed) or doi(parsed.get('text','')[:4000]),
            'authors_source_metadata': md.get('citation_author') or md.get('pdf_metadata',{}).get('author'),
            'publisher_source_metadata': md.get('citation_publisher'),
            'bibliographic_verification': 'REVIEW_OR_NOT_AVAILABLE;originalfirstpagepreserved;noauthorsinvented',
            'rights_status': asset['rights_status'], 'status': asset['status'],
            'normalized_text_hash': md.get('normalized_text_hash')})
    table(out / 'candidate_source_versions_inventory.csv', candidate_versions)
    table(out / "source_deduplication_report.csv", dedup)
    dispositions = []
    for source in sources:
        cid = source["candidate_id"]
        reviewed = [e for e in evidence if e["candidate_id"] == cid]
        available = [a for a in acquisition if a["candidate_id"] == cid]
        dispositions.append({"candidate_id": cid, "crop_ids": source["crop_ids"], "title": source["title"],
            "url": source["url"], "document_group": source_groups[cid],
            "downloaded_assets": sum(a['status'] == 'DOWNLOADED' for a in available),
            "reviewed_evidence": len(reviewed), "candidate_facts": sum(f['candidate_id'] == cid for f in facts),
            "review_status": "PARTIAL_SCOPED_REVIEW" if reviewed else "DOWNLOADED_REVIEW_PENDING" if cid in docs else "BLOCKED_ACQUISITION",
            "fulltext_status": "METHODS_RESULTS_REVIEWED_IN_PART" if any(e.get('study_type') == 'EXPERIMENTAL' for e in reviewed) else "TECHNICAL_OR_SYNTHESIS_SECTIONS_REVIEWED" if reviewed else "NOT_VERIFIED",
            "remaining_scope": "Complete all manifest sections and semantic legacy mapping; figures/supplements not verified unless specifically noted",
            "manifest_scope": source["sections"], "source_constraints": source["applicability_and_exclusions"],
            "blockers": [a.get('blocker') for a in available if a.get('blocker')],
            "rights_status": "REVIEW_BEFORE_REUSE", "independent_replication_status": "NOT_CLAIMED",
            "publication": False})
        if cid == 'S20':
            dispositions[-1]['review_status'] = 'MANIFEST_CROP_MISMATCH_RESEARCH_HOLD'
            dispositions[-1]['verified_crop_ids'] = sorted({e['crop_id'] for e in reviewed})
        else:
            dispositions[-1]['verified_crop_ids'] = sorted({e['crop_id'] for e in reviewed})
        if source.get('screening_status') == 'HOLD_DISCOVERY_ONLY':
            dispositions[-1]['review_status'] = 'DISCOVERY_ONLY_NOT_KNOWLEDGE'
    table(out / "source_review_dispositions.csv", dispositions)
    corrections = [e for e in evidence if e.get('verified_crop_correction')]
    table(out / "source_scope_corrections.csv", [{"candidate_id": e['candidate_id'],
          "manifest_crop_ids": source_by_id[e['candidate_id']]['crop_ids'], "actual_crop_id": e['crop_id'],
          "identity_verification": e['verified_crop_correction'], "evidence_id": e['evidence_id'],
          "status": "RESEARCH_HOLD_NO_ACTIVE_CORPUS_CORRECTION"} for e in corrections],
          ['candidate_id','manifest_crop_ids','actual_crop_id','identity_verification','evidence_id','status'])
    table(out / "baseline_source_snapshot_checks.csv", [{"source_version_id": v['source_version_id'],
          "registered_sha256": v['content_hash'], "local_original_verified": v['source_version_id'] in base_docs,
          "raw_path": base_docs.get(v['source_version_id'], {}).get('raw_path'),
          "normalized_text_hash": base_docs.get(v['source_version_id'], {}).get('metadata', {}).get('normalized_text_hash')}
          for v in tables['agro_source_versions']])
    table(out / "baseline_knowledge_mapping_review.csv", [{"fact_id": f['fact_id'], "crop_id": f['crop_id'],
          "fact_type": f['fact_type'], "age_basis": f.get('age_basis'), "review_status": f['review_status'],
          "explicit_measurements": f['fact_payload'].get('measurements'),
          "explicit_stage_code": f['fact_payload'].get('stage_code'),
          "mapping_disposition": "HOLD_SEMANTIC_REVIEW_NOT_SILENTLY_COUNTED_AS_MISSING_LITERATURE"} for f in tables['agro_facts']])
    if annotations_path:
        write(out / "reviewed_annotations.json", annotation_rows)
    write(out / 'snapshot_asset_pins.json', [{"candidate_id": cid,
          "selected_raw_sha256": doc['asset']['sha256'], "raw_path": doc['asset']['raw_path'],
          "structured_snapshot_path": doc['asset']['parsed_path'],
          "structured_snapshot_sha256": sha(Path(doc['asset']['parsed_path']).read_bytes()),
          "extraction_metadata": doc['metadata']} for cid, doc in docs.items()])
    common_fields = list(dict.fromkeys(k for f in facts for k in f)) or ["fact_id", "crop_id", "variable", "quantitative_value", "unit", "status"]
    subsets = {
        "growth_observations.csv": [f for f in facts if f["variable"] in GROWTH],
        "environmental_requirements.csv": [f for f in facts if f["variable"] not in GROWTH | PHYSIOLOGY
            and (f["knowledge_type"] != "CARE_RECOMMENDATION" or f['variable'] in {'kc','etc','et0'})],
        "physiological_observations.csv": [f for f in facts if f["variable"] in PHYSIOLOGY],
        "experimental_treatments.csv": [f for f in facts if f.get("study_type") == "EXPERIMENTAL"],
        "care_practices.csv": [f for f in facts if f["knowledge_type"] == "CARE_RECOMMENDATION"],
    }
    for name, values in subsets.items():
        table(out / name, values, common_fields)
    coverage, missing = make_coverage(facts, tables, source_groups, docs, base_docs, qc)
    table(out / "knowledge_coverage_matrix.csv", coverage)
    table(out / "missing_knowledge_search_targets.csv", missing)
    write(out / "source_lineage_groups.json", source_groups)
    receipt = {"created_at": now(), "snapshot_mode": snapshot_mode, "live_blocker": offline_reason or None,
               "input_snapshot": str(snapshot), "input_snapshot_sha256": sha((snapshot / "tables.json").read_bytes()),
               "live_counts": {k: None for k in tables} if not live_receipt else {k: len(v) for k, v in tables.items()},
               "snapshot_counts": {k: len(v) for k, v in tables.items()}, "candidate_documents": len(sources),
               "download_status": dict(Counter(a["status"] for a in acquisition)),
               "documents_with_downloaded_assets": len(docs), "candidate_evidence": len(evidence),
               "candidate_facts": len(facts), "coverage_status": dict(Counter(r["status"] for r in coverage)),
               "baseline_qc": dict(Counter(r["status"] for r in qc)),
               "historical_original_versions_verified": len(base_docs),
               "historical_captured_at": archival_receipt['utc'] if archival_receipt else None,
               "source_review_status": dict(Counter(r['review_status'] for r in dispositions)),
               "writes": {"postgres": 0, "minio": 0, "qdrant": 0, "provider_calls": 0, "published": 0},
               "environment": {"python": sys.version, "platform": platform.platform(),
                               "packages": {p: importlib.metadata.version(p) for p in ('requests','beautifulsoup4','PyMuPDF')}},
               "seed_policy": "No training, model inference, stochastic sampling or embeddings; deterministic explicit annotations",
               "inputs": {p: sha((root / p).read_bytes()) for p in MANIFESTS},
               "annotations_sha256": sha(annotations_path.read_bytes()) if annotations_path and annotations_path.exists() else None,
               "code_sha256": executing_code_sha256}
    if executing_code_sha256 != sha(Path(__file__).read_bytes()):
        raise RuntimeError('Pipeline code changed during execution; rerun into a fresh report directory')
    source_snapshot = out / 'sources'
    source_snapshot.mkdir()
    for relative in (*MANIFESTS, 'configs/rag_sources/agro_expansion_public_alternates.json',
                     'pipelines/knowledge/corpus_expansion.py', 'tests/test_corpus_expansion.py'):
        original = root / relative
        if original.exists():
            target = source_snapshot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(original.read_bytes())
    print('EXPORT', len(evidence), 'evidence', len(facts), 'facts; writing coverage and report', flush=True)
    write(out / "run_manifest.json", receipt)
    report(out, receipt, acquisition, evidence, facts, missing)
    write(out / "output_checksums.json", {str(p.relative_to(out)): sha(p.read_bytes()) for p in sorted(out.rglob("*")) if p.is_file()})
    print(dump(receipt))


def make_coverage(facts, tables, groups, docs, base_docs, qc):
    """Explicit candidate measurements drive coverage; legacy facts remain visible.

    Legacy unnormalized facts are exported in full, and counted separately as
    potential evidence. They cannot silently fill a verified matrix cell.
    """
    cells = defaultdict(list)
    for f in facts:
        cells[f["crop_id"], f["growth_stage"], f["variable"], f["knowledge_type"]].append(f)
    legacy = Counter(e["crop_id"] for e in tables["agro_evidence"])
    rows, missing = [], []
    excluded_urls = {crop: sorted({s["canonical_url"] for s in tables["agro_sources"] if s["crop_id"] == crop}) for crop in CROPS}
    for crop, stage, variable, kind in itertools.product(CROPS, STAGES, VARIABLES, KINDS):
        values = cells[crop, stage, variable, kind]
        # Candidate review never asserts coverage sufficient for field advice.
        status = "CONFLICTED" if any(f.get("conflict_note") for f in values) else "PARTIAL" if values else "MISSING"
        row = {"crop_id": crop, "growth_stage": stage, "variable": variable, "knowledge_type": kind,
               "independent_sources": len({f["document_group"] for f in values}),
               "experimental_studies": len({f["document_group"] for f in values if f.get("study_type") == "EXPERIMENTAL"}),
               "evidence_count": len({f["evidence_id"] for f in values}), "fact_count": len(values),
               "quantitative_values": [{"value": f.get("quantitative_value"), "unit": f.get("unit"), "fact_id": f["fact_id"]} for f in values],
               "applicability": sorted({f["applicability"] for f in values}),
               "source_verification": "EXACT_LOCAL_SNAPSHOT_REVIEW_REQUIRED" if values else "MISSING",
               "weather_observability": "WEATHER_VARIABLE_CONTEXT_ONLY" if variable in WEATHER_DIRECT else "RESEARCH_OR_UNAVAILABLE_INPUT",
               "weather_use": "NO_RUNTIME_RULE", "status": status,
               "legacy_evidence_for_crop_unmapped": legacy[crop],
               "scope_note": "GENERAL never propagates into stage-specific cells; legacy exports require semantic review"}
        rows.append(row)
        if not values:
            missing.append({"crop_id": crop, "scientific_name": CROPS[crop][0], "growth_stage": stage,
                            "variable": variable, "knowledge_type": kind, "status": "MISSING_VERIFIED_MAPPING",
                            "search_priority": "HIGH" if stage != "GENERAL" and (variable in GROWTH or variable in {"air_temperature", "air_relative_humidity", "vpd", "kc", "heat_stress"}) else "NORMAL",
                            "query": f'"{CROPS[crop][0]}" {stage.lower().replace("_", " ")} {variable.replace("_", " ")} {kind.lower().replace("_", " ")} methods results table leaf upland',
                            "exclude_existing_urls": excluded_urls[crop],
                            "exclude_manifest_urls": sorted(s["asset"]["requested_url"] for cid, s in docs.items()),
                            "dedup_policy": "Check source_lineage_groups + both manifests + DOI/title/authors/year/hash before new source",
                            "next_action": "REVIEW_DOWNLOADED_SECTIONS_AND_LEGACY_MAPPING_BEFORE_NEW_DISCOVERY",
                            "needed": "Original fulltext with crop/cultivar, production system, age basis, control, duration, measurements and locator; not a demand that every study measures everything"})
    return rows, missing


def report(out, receipt, acquisition, evidence, facts, missing):
    counts = receipt["snapshot_counts"]
    lines = ["# Agricultural corpus expansion and growth knowledge extraction", "",
             "Status: EXPERIMENTAL candidate corpus; production promotion NO-GO.", "",
             f"Execution UTC: {receipt['created_at']}. Inventory mode: **{receipt['snapshot_mode']}**.", "",
             f"Live blocker: {receipt['live_blocker'] or 'none'}. Live counts are null when live services cannot be read.", "",
             f"Historical input captured at {receipt.get('historical_captured_at')}: {counts['agro_sources']} sources, {counts['agro_source_versions']} source versions, "
             f"{counts['agro_evidence']} evidence, {counts['agro_facts']} facts. These are not newly measured live counts.", "",
             f"Acquisition: {receipt['candidate_documents']} manifest candidates; {receipt['documents_with_downloaded_assets']} with downloadable assets; statuses {dump(receipt['download_status'])}.", "",
             f"Reviewed exact-span candidates: {len(evidence)} evidence, {len(facts)} structured measurements/observations; all REVIEW_REQUIRED, runtime_eligible=false.", "",
             f"Historical evidence text checks: {dump(receipt['baseline_qc'])}. Normalized-only and unmatched excerpts require review.", "",
             "**Source correction: S20 is Brassica juncea (cải bẹ xanh), not the manifest's cai_cuc.** The original title/Methods support the corrected research mapping only. Active corpus records and supplied manifests are untouched. See source_scope_corrections.csv; never count S20 as cai_cuc evidence.", "",
             f"Source review dispositions: {dump(receipt['source_review_status'])}. This run does not claim exhaustive review of every downloaded fulltext, figure or supplement. Those tasks remain open, independently of the live-service blocker.", "",
             "## Methods and boundaries", "",
             "Both screening manifests are acquisition instructions, never numerical ground truth. Original response bytes are content-addressed. HTML paragraphs/headings, HTML/JATS tables and PDF physical pages are retained; PDF table geometry is available only where extraction succeeded. Exact quotes and offsets are checked against local versioned extraction. Printed page numbers remain null unless manually mapped. PDF table cells are not guaranteed to parse correctly; the reviewed numerical tables were additionally checked in rendered page images. Row interpretation and footnotes require source review. Document_sections contains the extraction audit, not a retrieval index. Only selected exact spans enter candidate_evidence/candidate_facts.", "",
             "The active schema registers crop/system-specific sources: multiple registry rows can be one document. URL/canonical URL, DOI, file hash, normalized text hash and 7-word containment are checked. Title similarity does not invent missing authors/year. Suspected derivatives share conservative lineage groups. Citation lineage not demonstrated by exact text/DOI remains review-required; no independent replication is claimed.", "",
             "The matrix maps only explicitly reviewed candidate measurements; all legacy records are exported in full but remain separately unmapped until semantic review. MISSING means missing verified mapping in this run, not proof that a paper or historical fact lacks the knowledge. GENERAL is separate from stage-specific knowledge. Populated cells remain PARTIAL or CONFLICTED: source/rights/expert and field applicability gates are incomplete. Source-reported conflicts remain attached to the corresponding candidate cells. No thresholds, crop-age stage intervals or instantaneous warning rules are inferred.", "",
             "Controlled temperature/RH are EXPERIMENTAL_CONDITION, not OPTIMAL_RANGE. Hydroponic, chamber, cultivar-specific and non-leaf-purpose findings retain restrictions. RH and tissue RWC are separate. DAS/DAT/DAC/DAE and after-germination ages remain separate. Physiological measurements are research knowledge, not Weather measurements. Soil/irrigation design may remain research context but never runtime input. ETc/Kc do not prescribe irrigation volume.", "",
             "Figures are not digitized automatically. Supplementary assets not downloaded/inspected are NOT_AVAILABLE; paper summaries cannot replace them. Source rights are retained as review-before-reuse unless explicitly verified; no public redistribution or indexing is performed.", "",
             "## Source disposition", "", "|Candidate|Role|HTTP/status|Blocker|", "|---|---|---|---|"]
    for a in acquisition:
        lines.append(f"|{a['candidate_id']}|{a['role']}|{a.get('http_status', '')}/{a['status']}|{str(a.get('blocker') or '').replace('|','/')}|")
    lines += ["", "## Deliverables and next stage", "",
              "source_inventory/source_versions_inventory/evidence_inventory/facts_inventory and matching JSONL preserve every historical record. Candidate inventories are separate. The five thematic CSV files retain complete design/provenance. knowledge_coverage_matrix is the full crop × stage × variable × type product. missing_knowledge_search_targets provides explicit gaps, search terms and excluded URLs. run_manifest and output_checksums pin inputs, code, environment and outputs.", "",
              "Next: restore authorized access to live services and take a read-only snapshot; reconcile historical IDs against it; resolve blocked fulltexts and licenses; inspect remaining scoped sections/tables/figures/supplements; complete semantic mapping of legacy facts; independently review candidate classifications and lineage. Rerun build with a fresh report directory. Do not publish or promote based on this phase.", "",
              "Production writes: PostgreSQL 0; MinIO 0; Qdrant 0; embeddings 0; Gemini/Groq/Judge calls 0. Weather/MOS and active RAG release code/configuration were not changed. Live integrity cannot be asserted while services are inaccessible."]
    (out / "CORPUS_EXPANSION_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("acquire", "recover", "snapshot-live", "build"))
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--recovery", type=Path)
    parser.add_argument("--offline-reason", default="")
    args = parser.parse_args()
    if args.command == "acquire":
        acquire(args.root, args.cache)
    elif args.command == "recover":
        if not args.recovery:
            parser.error("recover requires --recovery")
        recover(args.root, args.cache, args.recovery, args.snapshot)
    elif args.command == "snapshot-live":
        snapshot_live(args.root, args.cache)
    else:
        if not args.snapshot or not args.out:
            parser.error("build requires --snapshot and --out")
        build(args.root, args.snapshot, args.cache, args.out, args.annotations, args.offline_reason)


if __name__ == "__main__":
    main()
