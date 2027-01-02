// What the page's script writes, for a test: node page.js <app.js> <the data of /api/data> [<answers by their address>]
// A small stand-in for the browser: elements that keep their children and their text.
const fs = require('fs'), vm = require('vm');
const [app, data, answers] = [process.argv[2], JSON.parse(fs.readFileSync(process.argv[3])), JSON.parse(fs.readFileSync(process.argv[4]))];
class Element {
  constructor(tag = 'div') { Object.assign(this, { tag, nodes: [], style: {}, hidden: false, value: '', checked: false, clientWidth: 900, clientHeight: 300, offsetWidth: 50 }) }
  append(...nodes) { this.nodes.push(...nodes) }
  replaceChildren(...nodes) { this.nodes = nodes }
  before(...nodes) { this.parent?.push(...nodes) }
  replaceWith() {}
  querySelectorAll(s) { return s == 'button' ? this.all().filter(e => e.tag == 'button') : [] }
  querySelector() { return new Element() }
  getBoundingClientRect() { return { left: 0, right: 900, width: 900 } }
  setAttribute() {}
  focus() {}
  all() { return this.nodes.flatMap(n => n instanceof Element ? [n, ...n.all()] : []) }
  get firstChild() { return this.nodes[0] }
  get children() { return this.nodes }
  get parentElement() { return new Element() }
  get textContent() { return this.nodes.map(n => n instanceof Element ? n.textContent : String(n)).join(' ').replace(/ +/g, ' ') }
  set textContent(t) { this.nodes = [t] }
}
const known = {}, named = s => known[s] ||= new Element(), out = {};
const document = {
  querySelector: named, querySelectorAll: () => [], createElement: t => new Element(t), createElementNS: (_, t) => new Element(t),
  addEventListener() {}, fonts: { ready: new Promise(() => {}) },
};
const page = {
  document, localStorage: {}, location: { hash: '' }, history: {}, innerWidth: 1000, addEventListener() {}, scrollTo() {}, matchMedia: () => ({ matches: true }),
  Option: function (t) { return Object.assign(new Element('option'), { nodes: [t] }) }, console, encodeURIComponent, setTimeout,
  fetch: async url => ({ status: 200, json: async () => url == 'api/data' ? data : answers[url] ?? { error: 'not asked for in this test' } }),
};
vm.runInNewContext(fs.readFileSync(app, 'utf8') + '\n;globalThis.became = became; globalThis.showAll = () => { shelf = "all"; draw(); askQueries() };', page);
setTimeout(() => {
  page.showAll();
  setTimeout(() => {
    for (const s of ['#need', '#ld', '#o1', '#o2', '#o3', '#o4', '#nw', '#il', '#tn', '#fo', '#se', '#xl', '#up', '#wait']) out[s] = known[s]?.textContent ?? '';
    out.became = Object.fromEntries(Object.entries(answers).filter(([url]) => url.startsWith('api/message')).map(([url, m]) => [url.split('=')[1], page.became(m).join(' ')]));
    console.log(JSON.stringify(out));
    process.exit(0);
  }, 50);
}, 50);
