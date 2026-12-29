import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SourceTextModule,createContext} from 'node:vm';
import {fileURLToPath} from 'node:url';

const root=fileURLToPath(new URL('../',import.meta.url));
const foundation=process.env.LFC_FOUNDATION_SOURCE;
const context=createContext({});
const upstream=new SourceTextModule(readFileSync(foundation+'/js/lfc-presentation/navigation.mjs','utf8'),{context});
const website=new SourceTextModule(readFileSync(root+'src/website/presentation/navigation.mjs','utf8'),{context});
await website.link(name=>{assert.equal(name,'/assets/foundation/lfc-presentation/navigation.mjs');return upstream;});
await website.evaluate();
const attach=website.namespace.attachVendorFilter;

function element(value='') {
  const handlers={};
  return {value,hidden:false,textContent:'',focused:false,addEventListener(name,fn){handlers[name]=fn;},
          emit(name){handlers[name]();},focus(){this.focused=true;}};
}
function setup(empty=false) {
  const search=element(''),kind=element(''),reset=element(),status=element(),controls=element(),fallback=element();controls.hidden=true;
  const rows=[{textContent:'Élan Artist'},{textContent:'Alpha & Art'},{textContent:'Alpha Dealer'}];
  const group=(k,entries)=>({hidden:false,dataset:{vendorGroup:k},querySelectorAll(){return empty?[]:entries;}});
  const artist=group('artist',rows.slice(0,2)),dealer=group('dealer',rows.slice(2));
  const nodes={'[data-vendor-filter]':controls,'[data-vendor-search]':search,'[data-vendor-kind-filter]':kind,
               '[data-vendor-reset]':reset,'[data-vendor-status]':status,'[data-vendor-server-filter]':fallback};
  attach({querySelector:key=>nodes[key],querySelectorAll:()=>[artist,dealer]});
  return {search,kind,reset,status,controls,fallback,rows,artist,dealer};
}
test('initial complete list and no-JS enhancement activated',()=>{const v=setup();assert.equal(v.controls.hidden,false);assert.equal(v.fallback.hidden,true);assert.equal(v.status.textContent,'3 published listings');assert.ok(v.rows.every(r=>!r.hidden));});
test('case and canonical Unicode equivalent search',()=>{const v=setup();v.search.value='E\u0301LAN';v.search.emit('input');assert.equal(v.rows[0].hidden,false);assert.equal(v.rows[1].hidden,true);assert.equal(v.dealer.hidden,true);assert.equal(v.status.textContent,'1 of 3 published listings');});
test('kind and name combine',()=>{const v=setup();v.search.value='alpha';v.kind.value='dealer';v.kind.emit('change');assert.equal(v.artist.hidden,true);assert.equal(v.rows[2].hidden,false);assert.equal(v.status.textContent,'1 of 3 published listings');});
test('zero matches explicit, clear restores and focuses',()=>{const v=setup();v.search.value='absent';v.search.emit('input');assert.equal(v.status.textContent,'No matching vendors (3 published listings)');v.reset.emit('click');assert.ok(v.rows.every(r=>!r.hidden));assert.equal(v.search.focused,true);assert.equal(v.status.textContent,'3 published listings');});
test('empty directory remains distinct without filters',()=>{const v=setup(true);assert.equal(v.status.textContent,'0 published listings');assert.equal(v.artist.hidden,false);});

test('server-refined subset leaves fallback form visible',()=>{const fallback=element(); attach({querySelector:key=>key==='[data-vendor-server-filter]'?fallback:undefined});assert.equal(fallback.hidden,false);});
