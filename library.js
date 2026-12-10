'use strict';
const root = new URL('./', location.href);
const categories = [
  ['electron-hydrodynamics', 'Electron hydrodynamics', ['theory', 'experiments']],
  ['phonon-hydrodynamics', 'Phonon hydrodynamics', ['theory', 'experiments']],
  ['coupled-electron-phonon-hydrodynamics', 'Coupled electron–phonon hydrodynamics', ['theory']],
  ['relaxon-and-bte', 'Relaxon / solving BTE', ['theory']]
];
const byId = id => document.getElementById(id);
const papers = new Map();
const readmes = new Map();
let sources = {};

function pdfPath(file) {
  const url = new URL(file, root);
  if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname)) return null;
  const path = decodeURIComponent(url.pathname.slice(root.pathname.length));
  return path.endsWith('.pdf') && path.includes('/references/') ? path : null;
}
function paperURL(path) {
  const url = new URL('read.html', root);
  url.searchParams.set('file', path);
  return url.href;
}
function parsePapers(markdown, base = root) {
  const found = [];
  const seen = new Set();
  for (const match of markdown.matchAll(/\[([^\n]+?)\]\(([^)\n]+)\)/g)) {
    const url = new URL(match[2], new URL(base, root));
    const path = pdfPath(url.pathname.endsWith('/read.html') ? url.searchParams.get('file') || '' : url.href);
    if (path && !seen.has(path)) {
      found.push({ path, title: match[1] });
      seen.add(path);
    }
  }
  return found;
}
function selectLink(path, type) {
  for (const link of byId('papers').querySelectorAll('a')) {
    const selected = link.dataset[type] === path;
    if (selected) {
      link.setAttribute('aria-current', 'page');
      const category = link.closest('details');
      if (category) category.open = true;
    } else link.removeAttribute('aria-current');
  }
  document.body.classList.remove('show-list');
  byId('toggle').setAttribute('aria-expanded', 'false');
}
function replaceReader(src) {
  const reader = document.createElement('iframe');
  reader.id = 'reader';
  reader.title = 'Paper PDF viewer';
  reader.hidden = !src;
  if (src) reader.src = src;
  byId('reader').replaceWith(reader);
}
function showPaper(path, push = true) {
  const paper = papers.get(path);
  if (!paper) throw new Error('This paper is not in the library.');
  const pdf = new URL(path.split('/').map(encodeURIComponent).join('/'), root);
  selectLink(path, 'paper');
  document.title = paper.title + ' · Hydrodynamics Library';
  byId('title').textContent = paper.title;
  byId('paper-header').hidden = false;
  byId('actions').hidden = false;
  byId('welcome').hidden = true;
  byId('overview').hidden = true;
  const source = sources[path.split('/').pop()];
  byId('source').hidden = !source;
  if (source) byId('source').href = source;
  byId('download').href = pdf.href;
  byId('download').download = path.split('/').pop();
  const viewer = new URL('assets/pdfjs/web/viewer.html', root);
  viewer.searchParams.set('file', pdf.href);
  viewer.hash = 'page=1&zoom=page-width';
  replaceReader(viewer.href);
  if (push) history.pushState(null, '', paperURL(path));
}
function inline(parent, text, base = root) {
  const pattern = /\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|\*([^*]+)\*/g;
  let end = 0;
  for (const match of text.matchAll(pattern)) {
    parent.append(document.createTextNode(text.slice(end, match.index)));
    const el = document.createElement(match[1] ? 'a' : match[3] ? 'strong' : 'em');
    inline(el, match[1] || match[3] || match[4], base);
    if (match[1]) {
      const url = new URL(match[2], base);
      el.href = url.href;
      const path = pdfPath(url.pathname.endsWith('/read.html') ? url.searchParams.get('file') || '' : url.href);
      if (papers.has(path)) el.addEventListener('click', event => { event.preventDefault(); showPaper(path); });
    }
    parent.append(el);
    end = match.index + match[0].length;
  }
  parent.append(document.createTextNode(text.slice(end)));
}
function showReadme(path, push = true) {
  selectLink(path, 'readme');
  replaceReader();
  byId('actions').hidden = true;
  byId('welcome').hidden = true;
  byId('paper-header').hidden = false;
  byId('title').textContent = 'README';
  document.title = 'README · Hydrodynamics Library';
  const article = byId('overview');
  article.replaceChildren();
  article.hidden = false;
  let list = null, table = null;
  const base = new URL(path, root);
  for (const raw of readmes.get(path).split('\n')) {
    const line = raw.trim().replace(/^>\s*/, '');
    if (!line) { list = null; table = null; continue; }
    if (/^\|[\s:|-]+\|$/.test(line)) continue;
    if (line.startsWith('|')) {
      if (!table) { table = document.createElement('table'); article.append(table); }
      const row = document.createElement('tr');
      for (const cell of line.slice(1, -1).split('|')) { const td = document.createElement('td'); inline(td, cell.trim(), base); row.append(td); }
      table.append(row);
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    const el = document.createElement(heading ? 'h' + heading[1].length : line.startsWith('- ') ? 'li' : 'p');
    inline(el, heading ? heading[2] : line.replace(/^- /, ''), base);
    if (el.tagName === 'LI') {
      if (!list) { list = document.createElement('ul'); article.append(list); }
      list.append(el);
    } else { list = null; article.append(el); }
  }
  article.scrollTop = 0;
  if (push) { const url = new URL('./', root); url.searchParams.set('readme', path); history.pushState(null, '', url); }
}
function addList(parent, entries) {
  const list = document.createElement('ul');
  list.className = 'paper-list';
  for (const paper of entries) {
    papers.set(paper.path, paper);
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.textContent = paper.title;
    link.href = paperURL(paper.path);
    link.dataset.paper = paper.path;
    link.addEventListener('click', event => { event.preventDefault(); showPaper(paper.path); });
    item.append(link); list.append(item);
  }
  parent.append(list);
}
function addReadme(parent, path, label) {
  const link = document.createElement('a');
  link.className = 'readme';
  link.textContent = label;
  const url = new URL('./', root); url.searchParams.set('readme', path);
  link.href = url.href;
  link.dataset.readme = path;
  link.addEventListener('click', event => { event.preventDefault(); showReadme(path); });
  parent.append(link);
  return link;
}
function route() {
  const params = new URLSearchParams(location.search);
  if (params.has('file')) { showPaper(pdfPath(params.get('file')), false); return; }
  if (readmes.has(params.get('readme'))) { showReadme(params.get('readme'), false); return; }
  const id = location.hash.slice(1);
  const section = id && document.getElementById(id);
  const first = section?.querySelector('[data-paper]') || byId('papers').querySelector('[data-paper]');
  showPaper(first.dataset.paper, false);
}
function filter() {
  const query = byId('search').value.trim().toLocaleLowerCase();
  for (const item of byId('papers').querySelectorAll('li')) item.hidden = !item.textContent.toLocaleLowerCase().includes(query);
  for (const group of byId('papers').querySelectorAll('.group')) group.hidden = !group.querySelector('li:not([hidden])');
  for (const category of byId('papers').querySelectorAll('details')) {
    category.hidden = !category.querySelector('li:not([hidden])');
    if (query && !category.hidden) category.open = true;
  }
  byId('status').textContent = query && !byId('papers').querySelector('li:not([hidden])') ? 'No matching papers.' : '';
}
async function load() {
  const paths = ['README.md', ...categories.flatMap(([id, , folders]) => folders.map(folder => id + '/references/' + folder + '/zz-README.md'))];
  await Promise.all(paths.map(async path => {
    const response = await fetch(path);
    if (!response.ok) throw new Error('The reference list could not load. Please reload.');
    readmes.set(path, await response.text());
  }));
  sources = await fetch('paper-sources.json').then(response => response.json()).catch(() => ({}));
  const quick = document.createElement('details');
  quick.open = !new URLSearchParams(location.search).has('file');
  const quickTitle = document.createElement('summary'); quickTitle.textContent = 'Quick access'; quick.append(quickTitle);
  addList(quick, parsePapers(readmes.get('README.md')));
  byId('papers').append(quick);
  for (const [id, title, folders] of categories) {
    const category = document.createElement('details'); category.id = id;
    const summary = document.createElement('summary'); summary.textContent = title; category.append(summary);
    for (const folder of folders) {
      const path = id + '/references/' + folder + '/zz-README.md';
      const group = document.createElement('section'); group.className = 'group'; group.id = id + '-' + folder;
      const heading = document.createElement('h3'); heading.textContent = folder === 'theory' ? 'Theory' : 'Experiments'; group.append(heading);
      addList(group, parsePapers(readmes.get(path), id + '/references/' + folder + '/'));
      addReadme(group, path, 'README');
      category.append(group);
    }
    byId('papers').append(category);
  }
  addReadme(byId('papers'), 'README.md', 'Library README').id = 'library-readme';
  byId('status').textContent = '';
  byId('search').addEventListener('input', filter);
  byId('toggle').addEventListener('click', () => { const open = document.body.classList.toggle('show-list'); byId('toggle').setAttribute('aria-expanded', String(open)); });
  addEventListener('popstate', route);
  addEventListener('hashchange', route);
  route();
}
load().catch(error => { byId('status').textContent = error.message; });
