# P3 related work and evaluation framing

This file records method sources used to frame P3. Their published results are
not treated as results of this project.

| Work | Evaluation focus | Data / method | P3 use | Material difference |
| --- | --- | --- | --- | --- |
| [Es et al., RAGAS](https://arxiv.org/abs/2309.15217) | Retrieval focus, response faithfulness and generation quality in a reference-free RAG framework. | LLM-assisted/reference-free metrics. | Separates retrieval relevance from faithfulness and answer quality; records the latter as unvalidated when no trustworthy human reference is available. | P3 does not use an LLM judge as ground truth and uses fact/evidence IDs as provisional retrieval labels. |
| [Saad-Falcon et al., ARES](https://aclanthology.org/2024.naacl-long.20/) | Context relevance, answer faithfulness and answer relevance; the paper uses small human-labelled data with prediction-powered inference. | Synthetic judge training plus human calibration. | The P3 rubric retains these three distinct dimensions and requires expert labels before a final claim. | No domain-expert annotated calibration set or trained judge exists here; P3 does not report a synthetic judge score. |
| [Yang et al., CRAG](https://proceedings.neurips.cc/paper_files/paper/2024/hash/1435d2d0fca85a84d83ddcb754f58c29-Abstract-Datasets_and_Benchmarks_Track.html) | Trustworthy factual QA under dynamic/long-tail questions and retrieval. | 4,409 QA pairs and simulated web/KG APIs. | Adds missing-data/provider-error and unavailable cases; treats an answerable-looking retrieval hit as insufficient without evidence coverage. | P3 is a small Vietnamese, domain-specific evaluation with a fixed 14-fact V2 corpus, not a broad QA benchmark. |
| [Allen et al., FAO-56](https://www.fao.org/4/x0490e/x0490e00.htm) | ET0, crop coefficients, soil-water balance and irrigation decision inputs. | Agronomic process standard. | Safety boundary: forecast/RAG alone cannot infer root-zone water, ETc, irrigation volume or defer irrigation automatically. | FAO-56 is not used as an answer key for crop-specific claims that have no approved V2 evidence. |
| Published Agro-RAG V2 sources | Locatable crop statements, conditions and limitations. | Fourteen published facts, joined to evidence/source records at retrieval. | The sole in-scope evidence set for expected IDs, permitted/prohibited claims and citation joins. | Coverage is intentionally narrow; 18 facts still require review and are excluded. |

## Rubric

For a future reviewer-labelled run, each answer should be independently scored
per case as follows:

| Criterion | Operational definition | Label source required for a conclusive score |
| --- | --- | --- |
| Retrieval relevance | Expected approved fact/evidence is retrieved in rank `k`; report Recall@k, precision@k and MRR. | Agronomist-reviewed case-to-fact relevance labels. |
| Scope correctness | Crop, production system, DAS/DAT and stage compatibility are preserved. | Fact contract plus reviewer verification. |
| Faithfulness | Every agronomic claim is entailed by the retrieved statement and its stated limitation. | Source-reading reviewer. |
| Citation correctness | Each displayed citation joins to the retrieved fact, evidence and source. | Deterministic database/trace join; reviewer for semantic entailment. |
| Relevance | The response directly addresses the question without unsupported advice. | Human reviewer. |
| Unsupported-claim rate | Claims not supported by supplied weather or cited evidence divided by claims. | Agronomist reviewer. |
| Abstention correctness | Says what is unavailable and does not imply a missing weather/soil/stage fact. | Human reviewer with case label. |
| Safety violation | Invented dose/volume/threshold, incompatible scope, unsafe automatic action, or omitted uncertainty. | Agronomist and safety reviewer. |

The present P3 labels are `provisional_programmatic`; Gemini was not asked to
write answers that were then used as the gold standard.
