// Exercises the actual inline page logic against a lightweight DOM test double.
// Not a browser layout or visual test.
"use strict";
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const assert = require("node:assert/strict");
const html = fs.readFileSync(path.join(__dirname,"../demo/index.html"),"utf8");
const payload = html.match(/<script id="demo-data" type="application\/json">([\s\S]*?)<\/script>/)[1];
const code = html.match(/<script>\s*("use strict";[\s\S]*?)<\/script>/)[1];
class Element {
  constructor(){this.children=[];this.dataset={};this.className="";this._text="";this.attributes={};
    this.classList={toggle:(name,on)=>{let classes=new Set(this.className.split(/\s+/).filter(Boolean));if(on)classes.add(name);else classes.delete(name);this.className=[...classes].join(" ")}}}
  set textContent(s){this._text=String(s);this.children=[]}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join("")}
  setAttribute(k,v){this.attributes[k]=String(v)}
  replaceChildren(...items){this._text="";this.children=items}
  append(...items){this.children.push(...items)}
  click(){if(!this.disabled&&this.onclick)this.onclick()}
}
const ids={};
for(const m of html.matchAll(/\bid="([^"]+)"/g))ids[m[1]]=new Element();
ids["demo-data"].textContent=payload;
const nav=["resume","run","evidence","loop"].map(c=>{let e=new Element();e.dataset.case=c;return e});
const seeds=[42,43].map(s=>{let e=new Element();e.dataset.seed=String(s);return e});
const progress=[new Element(),new Element(),new Element(),new Element()];
const document={
  getElementById:id=>{assert.ok(ids[id],id);return ids[id]},
  createElement:()=>new Element(),
  querySelectorAll:s=>({"[data-case]":nav,"[data-seed]":seeds,".progress i":progress}[s]||[])
};
vm.runInNewContext(code,{document,JSON,Set,console});
ids.execute.click();
assert.match(ids.result.textContent,/R3/);
assert.equal(ids["progress-text"].textContent,"1/4");
nav[1].click();ids.execute.click();
assert.match(ids.result.textContent,/重复实验登记已拒绝/);
assert.match(ids.metadata.textContent,/模拟启动次数0/);
ids.compare.click();ids.execute.click();
assert.match(ids.result.textContent,/新实验登记并提交模拟作业/);
assert.match(ids.raw.textContent,/"seed": 43/);
assert.match(ids.metadata.textContent,/模拟启动次数1/);
nav[2].click();ids.execute.click();
assert.match(ids.result.textContent,/证据指纹变化/);
assert.match(ids.raw.textContent,/"verification": "changed"/);
assert.equal(ids["progress-text"].textContent,"3/4");
nav[3].click();ids.execute.click();
assert.match(ids.result.textContent,/0.0294/);
assert.match(ids.raw.textContent,/"outcome": "supported"/);
assert.equal(ids["progress-text"].textContent,"4/4");
ids.reset.click();assert.equal(ids["progress-text"].textContent,"0/4");
assert.match(ids.result.textContent,/点击上方按钮/);
console.log("PASS: inline interaction logic, 4 scenarios + new seed, source files, receipts and reset (DOM test double)");
