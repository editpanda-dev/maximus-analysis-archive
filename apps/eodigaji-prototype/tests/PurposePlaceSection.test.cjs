const test=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const ts=require('typescript')
const React=require('react')
const {renderToStaticMarkup}=require('react-dom/server')

function render(count,multiple=true){
  const filename=require('node:path').resolve(__dirname,'../src/PurposePlaceSection.tsx')
  const code=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText
  const m={exports:{}};new Function('require','module','exports',code)(require,m,m.exports)
  return renderToStaticMarkup(React.createElement(m.exports.PurposePlaceSection,{label:'카페',count,multiple},
    Array.from({length:count},(_,i)=>React.createElement('button',{key:i,'data-place-rank':i+1},`장소${i+1}`))))
}
test('long multi-purpose list keeps all stores within its own keyboard-scrollable region',()=>{
  const html=render(40)
  assert.match(html,/role="region"/)
  assert.match(html,/aria-label="카페 점포 목록 스크롤"/)
  assert.match(html,/tabindex="0"/)
  assert.match(html,/place-list-scroll/)
  assert.match(html,/장소40/)
  assert.equal((html.match(/data-place-rank=/g)||[]).length,40)
})
test('five stores activate independent scrolling but shorter and single-purpose lists stay natural',()=>{
  assert.match(render(5),/place-list-scroll/)
  assert.doesNotMatch(render(4),/place-list-scroll/)
  assert.doesNotMatch(render(40,false),/place-list-scroll/)
})
