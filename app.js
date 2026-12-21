'use strict';
const $=id=>document.getElementById(id), n=x=>Number(x||0).toLocaleString();
const statuses={indexed:'Indexed',partial:'Partial',boot_candidate:'Probable boot disk',blank:'Zero-filled image',unrecognized:'Unrecognized',error:'Error',pending:'Pending',unsupported:'Unsupported'};
const PAGE_SIZE=25;
let disks=[], filtered=[], selected=null, page=1, meta=null;
function el(tag,text,cl){const x=document.createElement(tag);if(text!==undefined&&text!==null)x.textContent=text;if(cl)x.className=cl;return x}
function add(parent,...nodes){parent.append(...nodes);return parent}
function badge(s){return el('span',statuses[s]||s,'tag '+s)}
function opt(sel,values){for(const v of [...new Set(values)].filter(Boolean).sort((a,b)=>a.localeCompare(b))) {const o=el('option',v);o.value=v;sel.append(o)}}
function diskname(d){return d.path.split('/').at(-1)}
function folder(d){return d.path.split('/').slice(0,-1).join(' / ')}
function terms(){return $('query').value.trim().toLowerCase().split(/\s+/).filter(Boolean)}
function fileText(f){return [f.path,f.type,f.evidence,f.confidence].filter(Boolean).join(' ').toLowerCase()}
function matchFile(f,t,ft){return (!ft||ft===f.type)&&t.every(q=>fileText(f).includes(q))}
const rank={indexed:0,partial:1,boot_candidate:2,blank:3,unrecognized:4,error:5,pending:6,unsupported:7};
function filter(){
 const t=terms(),ft=$('filetype').value,fs=$('filesystem').value,col=$('collection').value,st=$('status').value,fmt=$('format').value;
 filtered=disks.filter(d=>{
   if(col&&d.path.split('/')[0]!==col||fs&&d.filesystem!==fs||st&&d.status!==st||fmt&&d.format!==fmt)return false;
   if(ft&&!d.files.some(f=>f.type===ft))return false;
   if(!t.length)return true;
   const diskText=d._search;
   return t.every(q=>diskText.includes(q))||d.files.some(f=>(!ft||f.type===ft)&&t.every(q=>diskText.includes(q)||fileText(f).includes(q)));
 });
 const s=$('sort').value;
 filtered.sort((a,b)=>s==='files'?b.files.length-a.files.length||a.path.localeCompare(b.path):s==='name'?a.path.localeCompare(b.path):rank[a.status]-rank[b.status]||a.path.localeCompare(b.path));
 page=1;render(); if(selected)showDetail(selected);
}
function render(){
 const total=filtered.length, pages=Math.max(1,Math.ceil(total/PAGE_SIZE)); page=Math.min(page,pages);
 $('result-count').textContent=n(total)+' matching disk image'+(total!==1?'s':'')+' • '+n(filtered.reduce((a,d)=>a+d.files.length,0))+' listed files';
 $('page-label').textContent=total?'Page '+page+' of '+n(pages):'No results';$('prev').disabled=page===1;$('next').disabled=page>=pages;$('export').disabled=!total;
 const rows=$('rows');rows.replaceChildren();
 if(!total){const tr=el('tr'),td=el('td','No matching disk images. Try a different search or clear filters.','empty');td.colSpan=4;rows.append(add(tr,td));return;}
 for(const d of filtered.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE)){
   const tr=el('tr'); if(selected?.id===d.id)tr.classList.add('selected');
   const b=el('button',diskname(d),'disk-btn');b.type='button';b.addEventListener('click',()=>selectDisk(d));
   const td=add(el('td'),b,el('span',folder(d),'small')); const mt=terms(),ft=$('filetype').value;
   if(mt.length||ft){const matches=d.files.filter(f=>matchFile(f,mt,ft));if(matches.length)td.append(el('span',n(matches.length)+' directly matching file'+(matches.length>1?'s':''),'match'))}
   const fs=add(el('td'),el('span',d.filesystem||'—'),el('span',d.dos||d.format,'small'));
   const cnt=el('td',['indexed','partial'].includes(d.status)?n(d.files.length):'—','count');
   tr.append(td,fs,cnt,add(el('td'),badge(d.status)));rows.append(tr);
 }
}
function selectDisk(d){selected=d;history.replaceState(null,'',location.pathname+location.search+'#'+d.id);showDetail(d);render();if(innerWidth<760)$('detail').scrollIntoView({behavior:'smooth',block:'start'})}
function showDetail(d){
 const panel=$('detail-content');panel.replaceChildren();
 const h=el('div',null,'detail-header'),link=el('a','Original disk image ↗');link.href=d.url;link.target='_blank';link.rel='noopener noreferrer';
 add(h,badge(d.status),el('h2',diskname(d)),el('p',folder(d)),link);panel.append(h);
 const dl=el('dl',null,'meta');
 const items=[['Image format',d.format],['Image size',d.image_bytes!=null?n(d.image_bytes)+' bytes':'Not analyzed'],['Filesystem',d.filesystem||'Not identified'],['DOS evidence',d.dos||'Not identified'],['Sector geometry',d.sector_count?n(d.sector_count)+' × '+d.sector_size+' bytes':'Not known'],['Listed files',['indexed','partial'].includes(d.status)?n(d.files.length):'Not available']];
 if(d.boot)items.push(['Boot sectors',d.boot.sectors],['Boot load address',d.boot.load],['Boot init address',d.boot.init]);if(d.analysis_version)items.push(['Analyzed by',d.analysis_version]);if(d.reused_from)items.push(['Matched prior SHA-256',d.reused_from]);if(d.volume)items.push(['Volume',d.volume]);if(d.sha256)items.push(['SHA-256',d.sha256]);
 for(const [label,value] of items){const box=add(el('div'),el('dt',label),el('dd',value,label==='SHA-256'?'mono':''));if(label==='SHA-256')box.className='wide';dl.append(box)}panel.append(dl);
 if(d.dos_evidence)panel.append(el('div',d.dos_evidence,'evidence'));
 if(d.error||d.warnings?.length){const w=el('div',null,'warning');if(d.error)w.append(el('p',d.error));for(const warn of (d.warnings||[]).slice(0,15))w.append(el('p',warn));if(d.warnings?.length>15)w.append(el('p','Additional warnings are in catalog.json.'));panel.append(w)}
 const head=add(el('div',null,'file-header'),el('h3','Directory'),el('span',n(d.files.length)+' files'));panel.append(head);
 if(!d.files.length){
 const msg=d.status==='pending'?'This image is inventoried but has not yet been downloaded and analyzed.':d.status==='unsupported'?'This format is inventoried, but its decoder has not been implemented.':d.status==='unrecognized'?'No supported directory was identified.':d.status==='error'?'Analysis failed.':d.status==='boot_candidate'?'Probable Atari boot disk. No supported file directory; emulator confirmation is still needed.':d.status==='blank'?'The disk payload consists entirely of zero bytes.':'No active files were found in the directory.';
 panel.append(el('p',msg,'empty'));return;
 }
 const table=el('table',null,'file-list');const thead=add(el('thead'),add(el('tr'),el('th','Filename'),el('th','Type / evidence'),el('th','Size')));
 const tb=el('tbody');const t=terms(),ft=$('filetype').value;
 for(const f of d.files){
  const tr=el('tr');if((t.length||ft)&&matchFile(f,t,ft))tr.className='hit';
  const name=el('td',f.path+(f.locked?' *':''));if(f.date)name.append(el('span',f.date,'small'));
  const typ=add(el('td'),el('span',f.type),el('span',f.confidence,'tag '+f.confidence),el('span',f.evidence,'small'));
  if(f.warning)typ.append(el('span',f.warning,'small'));
  add(tr,name,typ,el('td',f.bytes!=null?n(f.bytes)+' B':f.sectors!=null?n(f.sectors)+' sec':'—','mono'));tb.append(tr)
 }
 add(table,thead,tb);panel.append(table);
}
function exportCsv(records=filtered,filename='holmes-disk-results.csv'){
 // CSV formula safety for filenames supplied by the remote archive.
 const q=v=>{let s=String(v??'');if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
 const counts=new Map();for(const d of records){if(d.sha256)counts.set(d.sha256,(counts.get(d.sha256)||0)+1)}
 const lines=[['Disk path','Format','Status','Filesystem','DOS','Directory files','Original URL','Sector count','Sector size','Image bytes','SHA-256','Identical copies in report','Analysis version','Scanner evidence','Manual result','DOS observed','Files observed','Notes']];
 for(const d of records)lines.push([d.path,d.format,d.status,d.filesystem,d.dos,d.files.length,d.url,d.sector_count,d.sector_size,d.image_bytes,d.sha256,counts.get(d.sha256),d.analysis_version,d.dos_evidence,'','','','']);
 const blob=new Blob([lines.map(r=>r.map(q).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);
 const a=el('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
async function init(){
 try{
  const response=await fetch('catalog.json');if(!response.ok)throw Error('HTTP '+response.status);
  meta=await response.json();if(meta.schema!==1||!Array.isArray(meta.disks))throw Error('Unsupported catalog schema');
  disks=meta.disks;for(const d of disks){d.files=d.files||[];d._search=[d.path,d.format,d.status,d.filesystem,d.dos,d.dos_evidence,d.volume].filter(Boolean).join(' ').toLowerCase()}
  const s=meta.summary.statuses,indexed=(s.indexed||0)+(s.partial||0),pending=s.pending||0,attempted=disks.length-pending-(s.unsupported||0),pct=100*attempted/disks.length;
  $('stats').replaceChildren(...[['Total disk images',disks.length],['Directories indexed',indexed],['Files discovered',meta.summary.files],['Awaiting analysis',pending]].map(([label,v])=>add(el('div'),el('span',label),el('strong',n(v)))));
  $('progress-bar').style.width=pct+'%';document.querySelector('.progress').setAttribute('aria-valuenow',pct.toFixed(2));$('coverage-label').textContent=n(attempted)+' attempted · '+pct.toFixed(1)+'% of inventory · '+n(s.unsupported)+' unsupported · '+n(s.unrecognized)+' unrecognized · '+n(s.boot_candidate)+' probable boot';
  $('updated').textContent='Catalog updated '+new Date(meta.generated_at).toISOString().slice(0,10);$('version').textContent='Analyzer '+meta.analyzer_version;
  opt($('collection'),disks.map(d=>d.path.split('/')[0]));opt($('filesystem'),disks.map(d=>d.filesystem));opt($('filetype'),disks.flatMap(d=>d.files.map(f=>f.type)));opt($('format'),disks.map(d=>d.format));
  for(const [k,v] of Object.entries(statuses)){const o=el('option',v);o.value=k;$('status').append(o)}
  for(const id of ['collection','filesystem','filetype','status','format','sort'])$(id).addEventListener('change',filter);
  let timer;$('query').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(filter,120)});
  $('clear').addEventListener('click',()=>{for(const id of ['query','collection','filesystem','filetype','status','format'])$(id).value='';filter();$('query').focus()});
  $('prev').addEventListener('click',()=>{page--;render()});$('next').addEventListener('click',()=>{page++;render()});$('export').addEventListener('click',()=>exportCsv());
  $('unrecognized-report').disabled=!(s.unrecognized||0);$('unrecognized-report').addEventListener('click',()=>exportCsv(disks.filter(d=>d.status==='unrecognized'),'holmes-unrecognized-disks.csv'));
  const initialStatus=new URLSearchParams(location.search).get('status');if(initialStatus&&Object.hasOwn(statuses,initialStatus))$('status').value=initialStatus;
  const id=location.hash.slice(1);selected=disks.find(d=>d.id===id)||null;filter();if(selected)showDetail(selected)
 }catch(e){
  $('rows').replaceChildren(add(el('tr'),Object.assign(el('td','Catalog could not load. Serve these files through GitHub Pages or run python -m http.server locally. '+e.message,'empty'),{colSpan:4})));
  $('updated').textContent='Catalog unavailable';
 }
}
init();
