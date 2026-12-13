// Reproducible annotation workbooks, authored only with the shared Artifact Tool.
// Usage: node review_workbooks.mjs <payload.json> <new output directory> <runtime directory>
import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';

const [input, destination, runtime] = process.argv.slice(2);
if (!input || !destination || !runtime) throw new Error('Payload, new output directory and shared runtime directory required');
const require = createRequire(pathToFileURL(path.join(path.resolve(runtime), 'entry.mjs')));
const {Workbook, SpreadsheetFile} = await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const payloadBytes = await fs.readFile(input);
const payload = JSON.parse(payloadBytes.toString('utf8'));
await fs.mkdir(destination, {recursive: false});
await fs.writeFile(path.join(destination, 'source_payload.json'), payloadBytes);
const manifest = {payloadSha256: createHash('sha256').update(payloadBytes).digest('hex'), sourceBindings: payload.sourceBindings, files: {}, books: [], reviewerLabelsCreated: 0};

function column(index) {
  let result = '';
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) result = String.fromCharCode(65 + (n - 1) % 26) + result;
  return result;
}

for (const spec of payload.books) {
  const book = Workbook.create();
  const previews = [];
  for (const [si, definition] of spec.sheets.entries()) {
    const sheet = book.worksheets.add(definition.name);
    const fields = definition.columns;
    const body = definition.rows.map(row => fields.map(k => {
      let value = row[k] ?? null;
      if (typeof value === 'object' && value !== null) value = JSON.stringify(value);
      if (definition.numericFields?.includes(k) && value !== null && value !== '') value = Number(value);
      if (value === '') return null;
      if (typeof value === 'string' && value.startsWith('=')) return "'" + value;
      return value;
    }));
    const values = [fields, ...body];
    const end = column(fields.length - 1);
    sheet.getRange(`A1:${end}${values.length}`).values = values;
    sheet.showGridLines = false;
    sheet.getRange(`A1:${end}${values.length}`).format.font = {name: 'Arial', size: 10, color: '#202A35'};
    sheet.getRange(`A1:${end}${values.length}`).format.wrapText = true;
    sheet.getRange(`A1:${end}${values.length}`).format.verticalAlignment = 'top';
    sheet.getRange(`A1:${end}1`).format = {fill: '#24364A', font: {name: 'Arial', size: 10, bold: true, color: '#FFFFFF'}, rowHeight: 34, horizontalAlignment: 'center', verticalAlignment: 'center', wrapText: true};
    for (let ci = 0; ci < fields.length; ci++) {
      const key = fields[ci];
      const range = sheet.getRange(`${column(ci)}1:${column(ci)}${values.length}`);
      range.format.columnWidth = definition.widths?.[key] ?? 24;
      if (definition.editableFields?.includes(key) && values.length > 1) {
        const edit = sheet.getRange(`${column(ci)}2:${column(ci)}${values.length}`);
        edit.format.fill = '#FFF3D6';
        if (definition.scoreFields?.includes(key)) {
          edit.dataValidation = {rule: {type: 'whole', operator: 'between', formula1: 0, formula2: 4}};
        } else if (['human_verified_label', 'relevance_grade'].includes(key)) {
          edit.dataValidation = {rule: {type: 'whole', operator: 'between', formula1: 0, formula2: 3}};
        } else if (['answerability', 'crop_match', 'stage_match', 'cultivation_match', 'content_preservation'].includes(key)) {
          edit.dataValidation = {rule: {type: 'list', values: ['true', 'false']}};
        } else if (key === 'annotation_status') {
          edit.dataValidation = {rule: {type: 'list', values: definition.scoreFields ? ['UNREVIEWED', 'HUMAN_REVIEWED'] : ['UNANNOTATED', 'HUMAN_VERIFIED']}};
        }
        if (['reviewer_id', 'reviewed_at'].includes(key)) edit.setNumberFormat('@');
      }
      if (definition.numericFields?.includes(key)) range.setNumberFormat('0');
    }
    // Fit all visible text without shrinking the scientific data fonts.
    for (let ri = 0; ri < body.length; ri++) {
      let lines = 1;
      for (let ci = 0; ci < fields.length; ci++) {
        const text = String(body[ri][ci] ?? '');
        const width = definition.widths?.[fields[ci]] ?? 24;
        const estimate = text.split('\n').reduce((n, s) => n + Math.max(1, Math.ceil(s.length / (width * 1.05))), 0);
        lines = Math.max(lines, estimate);
      }
      sheet.getRange(`A${ri + 2}:${end}${ri + 2}`).format.rowHeight = Math.min(400, Math.max(definition.minimumRowHeight ?? 24, lines * 14 + 8));
    }
    if (definition.table !== false && body.length) sheet.tables.add(`A1:${end}${values.length}`, true, `ReviewTable_${si}`);
    if (body.length > 20) {
      sheet.freezePanes.freezeRows(1);
      if (definition.freezeColumns) sheet.freezePanes.freezeColumns(definition.freezeColumns);
    }
    previews.push({name: definition.name, range: definition.previewRange ?? `A1:${column(Math.min(5, fields.length - 1))}${Math.min(5, values.length)}`});
  }
  book.recalculate();
  const inspected = await book.inspect({kind: 'workbook,sheet,table', maxChars: 2200, tableMaxRows: 2, tableMaxCols: 4, tableMaxCellChars: 100});
  await fs.writeFile(path.join(destination, `${spec.id}_inspection.ndjson`), inspected.ndjson);
  const errors = await book.inspect({kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!', options: {useRegex: true, maxResults: 20}, maxChars: 1800});
  await fs.writeFile(path.join(destination, `${spec.id}_errors.ndjson`), errors.ndjson);
  for (let i = 0; i < previews.length; i++) {
    const preview = await book.render({sheetName: previews[i].name, range: previews[i].range, scale: 1, format: 'png'});
    await fs.writeFile(path.join(destination, `${spec.id}_preview_${i + 1}.png`), new Uint8Array(await preview.arrayBuffer()));
  }
  const file = path.join(destination, spec.filename);
  const output = await SpreadsheetFile.exportXlsx(book);
  await output.save(file);
  manifest.books.push({filename: spec.filename, sheets: spec.sheets.map(s => ({name: s.name, rows: s.rows.length, columns: s.columns.length})), humanLabels: 0, formulas: 0});
  console.log(JSON.stringify(manifest.books.at(-1)));
}
for (const filename of await fs.readdir(destination)) {
  const bytes = await fs.readFile(path.join(destination, filename));
  manifest.files[filename] = createHash('sha256').update(bytes).digest('hex');
}
manifest.builderSha256 = createHash('sha256').update(await fs.readFile(new URL(import.meta.url))).digest('hex');
await fs.writeFile(path.join(destination, 'workbook_manifest.json'), JSON.stringify(manifest, null, 2));
console.log(JSON.stringify({exportComplete: true, workbookCount: manifest.books.length, exitCode: process.exitCode ?? null}));
