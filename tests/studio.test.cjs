// Minimal DOM unit harness: verifies planner logic without browser dependencies.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
function fixture(){
  class Element{ constructor(tag='div'){this.tagName=tag.toUpperCase();this.value='';this.checked=false;this.children=[];this.textContent='';}setAttribute(k,v){this[k]=v;}append(...xs){this.children.push(...xs);}replaceChildren(...xs){this.children=xs;}addEventListener(){} }
  const elements=new Map();const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const ctx=vm.createContext({document:{getElementById:get,createElement:t=>new Element(t)}, URL:{revokeObjectURL(){}},console,Map,setTimeout});
  const source=fs.readFileSync(path.join(__dirname,'../src/framerelay/static/studio.js'),'utf8');vm.runInContext(source,ctx);
  for(const [id,value] of Object.entries({title:'Project',width:'1080',height:'1920',fps:'24',cover:'0',srt:''}))get(id).value=value;
  get('normal').checked=true;get('burn').checked=true;
  return {run:source=>vm.runInContext(source,ctx),get};
}
test('adds, reorders, exports scenes',()=>{const f=fixture();f.run("add();add();state.shots[0].visual='a.png';state.shots[1].visual='b.mp4';state.shots[1].duration=3;move(1,-1)");assert.equal(f.run('getManifest().shots[0].visual'),'b.mp4');assert.equal(f.run('getManifest().shots[0].duration'),3);assert.equal(f.run('getManifest().shots.length'),2);assert.equal(f.run('getManifest().canvas.fps'),24);});
test('rejects empty or invalid input',()=>{const f=fixture();assert.throws(()=>f.run('getManifest()'),/at least one/);f.run('add()');assert.throws(()=>f.run('getManifest()'),/no visual/);f.run("state.shots[0].visual='a.png'");f.get('width').value='1081';assert.throws(()=>f.run('getManifest()'),/even/);});
test('retains advanced settings from imports',()=>{const f=fixture();f.run("state.base={background_audio:'ambient.wav',subtitles:{font:'Noto Sans',size:52}};add();state.shots[0].visual='x.png'");assert.equal(f.run('getManifest().background_audio'),'ambient.wav');assert.equal(f.run('getManifest().subtitles.size'),52);});
test('budget accounts for retries and usable seconds',()=>{const f=fixture();for(const [id,value] of Object.entries({'budget-clip':'6','budget-credits':'18','budget-attempts':'2','budget-price':'.63','budget-usable':'1','budget-fraction':'1'}))f.get(id).value=value;f.run("add();state.shots[0].visual='a.mp4';state.shots[0].duration=120;calcBudget()");assert.match(f.get('budget-result').textContent,/20 usable clips · 40 attempts · 720\.0 credits · 453\.60/);});
test('locked dialogue requires explicit frame cuts and no per-shot audio',()=>{
 const f=fixture();f.get('master').value='audio/master.wav';f.get('master-gain').value='-2.5';f.get('srt').value='audio/dialogue.srt';
 f.run("add();state.shots[0].visual='a.png'");assert.throws(()=>f.run('getManifest()'),/explicit duration/);
 f.run("state.shots[0].duration=1;state.shots[0].voice='old.wav'");assert.throws(()=>f.run('getManifest()'),/clear per-shot voice/);
 f.run("state.shots[0].voice='';state.shots[0].visual='a.mp4'");assert.throws(()=>f.run('getManifest()'),/turn off source sound/);
 f.run("state.shots[0].use_source_audio=false");assert.equal(f.run('getManifest().dialogue_audio'),'audio/master.wav');assert.equal(f.run('getManifest().dialogue_gain_db'),-2.5);assert.equal(f.run('getManifest().subtitles.srt'),'audio/dialogue.srt');
 f.get('master').value='';assert.equal(f.run('getManifest().dialogue_audio'),undefined);
});
