import assert from 'node:assert/strict';
import {test} from 'node:test';
import {selectedWeatherContext} from '../src/lib/weather-selection.ts';
const location={latitude:14,longitude:109};
const selection={...location,mode:'open_meteo',snapshotAt:'2026-11-28T12:00:00Z',window:{start:'2026-11-29T00:00:00+07:00',end:'2026-11-30T00:00:00+07:00',label:'29/11'}};
test('hourly selection binds source, snapshot and exact window, without forecast values',()=>{
 const context=selectedWeatherContext(selection,location);assert.equal(context.weather_mode,'open_meteo');assert.equal(context.weather_snapshot_at,selection.snapshotAt);assert.deepEqual(context.dashboard_window,selection.window);assert.equal(context.weather_run_id,undefined);assert.equal(context.temperature,undefined);
});
test('changing farm never reuses a previous weather selection',()=>{assert.equal(selectedWeatherContext(selection,{latitude:13.75,longitude:109}),undefined);});
test('AI and hourly selections never inherit each others provenance',()=>{
 const context=selectedWeatherContext({...selection,mode:'ai_experimental',runId:'saved-run'},location);assert.equal(context.weather_mode,'ai_experimental');assert.equal(context.weather_run_id,'saved-run');assert.equal(context.weather_snapshot_at,undefined);
});
test('invalid or unbound selections cannot override the chat source',()=>{
 for(const change of [{snapshotAt:undefined},{window:{start:'wrong',end:'wrong'}},{window:{start:selection.window.end,end:selection.window.start}},{mode:'ai_experimental',runId:undefined}])assert.equal(selectedWeatherContext({...selection,...change},location),undefined);
 assert.equal(selectedWeatherContext(undefined,location),undefined);
});
