// SPDX-License-Identifier: BSD-3-Clause
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../luci-app-fluxpeer/htdocs/luci-static/resources/view/fluxpeer/overview.js'), 'utf8');
const calls = [], notices = [];
let reloads = 0, fail = false;
const status = {ok:true,joined:true,status:[
    {interface:{name:'fp0',device_id:'device-a',control:'https://a.example',up:true},peers:[]},
    {interface:{name:'fp1',device_id:'device-b',control:'https://b.example',up:false},peers:[]}
]};
function E(tag,attrs,children) { return {tag,attrs,children,handlers:{},addEventListener(k,f){this.handlers[k]=f;}}; }
const view = new Function('view','rpc','ui','E','_','window',source)(
    {extend:x=>x}, {declare:spec=>async(...args)=>{
        calls.push([spec.method,...args]);
        if (spec.method==='status') return status;
        if (spec.method==='log') return {ok:true,log:''};
        return fail ? {ok:false,message:'cleanup failed'} : {ok:true};
    }}, {addNotification:(_,msg,level)=>notices.push([msg,level])}, E, x=>x,
    {confirm:()=>true,location:{reload:()=>reloads++}}
);
function nodes(tree) {
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    return tree && typeof tree==='object' ? [tree,...nodes(tree.children)] : [];
}
(async()=>{
    const tree = view.render(await view.load()), flat = nodes(tree), text = JSON.stringify(tree);
    for (const value of ['fp0','fp1','device-a','device-b','https://a.example','https://b.example','Joined, down']) assert(text.includes(value));
    assert(flat.some(n=>n.tag==='button' && n.children==='Join'),'joining another network stays available');
    for (const [label,method] of [['Down','down'],['Up','up'],['Leave','leave']]) {
        flat.filter(n=>n.tag==='button' && n.children===label)[1].handlers.click();
        await new Promise(r=>setImmediate(r));
        assert.deepEqual(calls.at(-1),[method,'fp1']);
    }
    assert.equal(reloads,3);
    fail = true;
    flat.filter(n=>n.tag==='button' && n.children==='Leave')[0].handlers.click();
    await new Promise(r=>setImmediate(r));
    assert.equal(reloads,3); assert.equal(notices.at(-1)[1],'danger');
    console.log('PASS: two-member identity, scoped lifecycle actions, join availability and visible failures');
})().catch(e=>{console.error(e);process.exitCode=1;});
