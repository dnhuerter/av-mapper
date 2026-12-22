'use strict';
const byId=id=>document.getElementById(id);
const send=action=>window.webkit?.messageHandlers.av.postMessage(action);
const start=byId('start'), board=byId('board'), plot=byId('plot');
let current, view='time', messageTimer;
const reduce=matchMedia('(prefers-reduced-motion: reduce)');
const fmt=seconds=>{
  const mins=Math.round(seconds/60);
  if(!seconds)return '–';
  if(!mins)return '<1 min';
  return mins>=60?Math.floor(mins/60)+' h '+String(mins%60).padStart(2,'0')+' min':mins+' min';
};
function day(s){
  if(!s)return '–';
  const date=s instanceof Date?s:new Date(s.slice(0,10)+'T12:00:00');
  return isNaN(date)?'–':date.toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric'});
}
function element(tag,text,cls){
  const n=document.createElement(tag); if(cls)n.className=cls;
  if(text!==undefined)n.textContent=text; return n;
}
function notice(text,timeout=0){
  clearTimeout(messageTimer);
  byId('driveError').hidden=true;
  byId('folderHint').replaceChildren();
  const el=byId('message'); el.hidden=!text; el.textContent=text;
  if(timeout)messageTimer=setTimeout(()=>notice(''),timeout);
}
const checking=byId('checking'),line=byId('checkLine'),checkCount=byId('checkCount');
const checkSteps={
  start:'I’m opening your project.',
  archive:'I’m reading the saved project index.',
  drive:'I’m looking for documents and recordings in Google Drive.',
  documents:'I’m looking for documents in your folders.',
  recordings:'I’m looking for audio files in your folders.',
  audio:'I’m checking how long each recording is.',
  metadata:'I’m reading the recording names from Drive.',
  overview:'I’m putting your project overview together.'
};
let estimateTimer;
function remaining(seconds){
  if(seconds<5)return 'a few seconds left';
  if(seconds<60)return 'about '+Math.ceil(seconds/5)*5+' s left';
  if(seconds<3600)return 'about '+Math.round(seconds/60)+' min left';
  return 'about '+Math.ceil(seconds/3600)+' h left';
}
function showProgress({phase,done=0,total=0,scripts=false,elapsed=0}){
  clearInterval(estimateTimer);
  let step=checkSteps[phase];
  if(scripts&&phase==='audio')step='I’m checking recording lengths and matching file names to scripts.';
  if(scripts&&phase==='metadata')step='I’m matching recording names to scripts.';
  if(byId('checkStep').textContent!==step)byId('checkStep').textContent=step;
  const bar=line.firstElementChild;
  line.setAttribute('aria-label',phase==='overview'?'Project overview progress':'Recordings checked');
  if(!total){
    line.removeAttribute('aria-valuenow');
    line.removeAttribute('aria-valuemax');
    bar.style.removeProperty('transform');
    checkCount.textContent=done?done+' found':'';
    return;
  }
  line.setAttribute('aria-valuemax',total);
  line.setAttribute('aria-valuenow',done);
  bar.style.transform='scaleX('+done/total+')';
  if(phase==='overview'){
    const stages=['Grouping files','Preparing entries','Building timeline','Recording types','Overview ready'];
    checkCount.textContent=done+'% · '+stages[Math.floor(done/25)];
    return;
  }
  const count=done+' / '+total+(total===1?' recording':' recordings');
  checkCount.textContent=count;
  // Only estimate the measured recording pass, once a full worker batch has finished.
  if(done<4||elapsed<2||done>=total)return;
  const end=performance.now()+1000*elapsed*(total-done)/done;
  function tick(){
    const seconds=(end-performance.now())/1000;
    checkCount.textContent=seconds>0?count+' · '+remaining(seconds):count;
    if(seconds<=0)clearInterval(estimateTimer);
  }
  tick();
  estimateTimer=setInterval(tick,1000);
}
function busy(value){
  for(const id of ['scan','archive','refresh','docs','audio','drive'])byId(id).disabled=value;
  for(const row of document.querySelectorAll('#projects button,#undoRemove'))row.disabled=value;
  notice('');
  clearInterval(estimateTimer);
  if(value){
    hideUndo();
    if(document.body.classList.contains('red'))byId('mode').after(checking);
    else byId('photo').append(checking);
    showProgress({phase:'start'});
  }
  checking.hidden=!value;
}
function swap(target){
  if(!target.hidden)return;
  const from=target===board?start:board;
  document.body.classList.toggle('red',target===board);
  target.classList.remove('leaving');
  target.hidden=false;
  if(reduce.matches)from.hidden=true;
  else{
    from.classList.add('leaving');
    setTimeout(()=>{
      if(from.classList.contains('leaving')){from.hidden=true;from.classList.remove('leaving')}
    },165);
  }
  window.scrollTo(0,0);
}
function svg(tag,attrs={},text){
  const el=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
  if(text!==undefined)el.textContent=text;
  return el;
}
const detailLimit=12;
let timelineOffset, ordered=[], ranges=[];

// Keep calendar boundaries intact. For a single day or undated files, use take numbers.
function periods(tracks){
  const distinct=new Set(tracks.map(r=>r.date?.slice(0,10)||''));
  let groups=[];
  if(distinct.size===1){
    const size=Math.ceil(tracks.length/4);
    for(let i=0;i<tracks.length;i+=size){
      const items=tracks.slice(i,i+size);
      const first=ordered.indexOf(items[0])+1;
      groups.push({items,title:'Takes '+first+'–'+(first+items.length-1)});
    }
  }else{
    const undated=tracks.filter(t=>!t.date);
    if(undated.length)groups.push({items:undated,title:'Undated'});
    const dated=tracks.slice(undated.length);
    const slots=4-groups.length;
    // Choose the finest calendar unit that fits, then combine adjacent periods.
    let buckets;
    for(const length of [10,7,4]){
      const map=new Map();
      for(const r of dated){
        const key=r.date.slice(0,length);
        if(!map.has(key))map.set(key,[]);
        map.get(key).push(r);
      }
      if(map.size===1&&buckets)break;
      buckets=[...map.values()];
      if(buckets.length<=slots)break;
    }
    const count=Math.min(slots,buckets.length);
    for(let i=0;i<count;i++){
      const items=buckets.slice(Math.floor(i*buckets.length/count),Math.floor((i+1)*buckets.length/count)).flat();
      const a=day(items[0].date),b=day(items.at(-1).date);
      const title=a===b?a:a.slice(-4)!==b.slice(-4)?a.slice(3)+' – '+b.slice(3):
        a.slice(3,6)!==b.slice(3,6)?a.slice(3,6)+' – '+b.slice(3):a.slice(0,2)+'–'+b;
      groups.push({items,title});
    }
  }
  return groups.map(({items,title})=>items.length===1?items[0]:{
    items,title,seconds:items.reduce((sum,t)=>sum+t.seconds,0)
  });
}
function backRange(){
  const previous=ranges.pop();
  showTimeline(previous.offset);
  plot.querySelectorAll('.moment')[previous.index]?.focus({preventScroll:true});
}
function filterRows(tracks){
  const rows=byId('rows');
  if(!tracks&&!rows.hasAttribute('data-filtered'))return;
  const visible=tracks&&new Set(tracks.map(r=>r.row));
  Array.from(rows.children).forEach((row,i)=>{row.hidden=!!visible&&!visible.has(i)});
  rows.toggleAttribute('data-filtered',!!tracks);
}
function showTimeline(offset){
  const level=ranges.at(-1);
  filterRows(level?.items);
  let tracks=level?.items||ordered;
  const compact=tracks.length>detailLimit;
  if(compact){
    const latest=!level&&tracks.at(-1).date;
    tracks=latest?[...periods(tracks.slice(0,-1)),tracks.at(-1)]:periods(tracks);
  }
  const rail=strands(current,tracks);
  const legend=byId('legend');
  const prompt=compact?'Select a group':'Select a recording';
  legend.textContent=prompt;
  const preview=e=>{
    const item=e.target.closest('.moment');
    legend.textContent=item?.dataset.description||prompt;
  };
  rail.onmouseover=preview;
  rail.addEventListener('focusin',preview);
  rail.onmouseleave=()=>{legend.textContent=prompt};
  rail.addEventListener('focusout',rail.onmouseleave);
  plot.replaceChildren(rail);
  if(level){
    const head=element('div',undefined,'range-nav');
    const back=element('button','← '+(ranges.at(-2)?.title||'Full timeline'));
    back.onclick=backRange;
    head.append(back,element('span',level.title+' · '+level.items.length+' recordings','mono'));
    rail.before(head);
  }
  if(compact)rail.classList.add('compact');
  rail.scrollLeft=offset??rail.scrollWidth;
}
function strands(data,dates,detail=false){
  if(!dates.length)return element('p','No audio found yet.');
  const latest=ordered.at(-1);
  const hasOutside=dates.some(r=>r.outside);
  const max=dates.reduce((m,r)=>Math.max(m,r.seconds),1);
  const rail=element('div',undefined,'rail');
  rail.classList.toggle('shallow',!detail);
  rail.classList.toggle('both',hasOutside);
  rail.style.setProperty('--tracks-width',dates.length*222+'px');
  rail.tabIndex=0;
  rail.setAttribute('role','region');
  rail.setAttribute('aria-label','Recording timeline. Scroll sideways to browse.');
  dates.forEach((r,i)=>{
    const item=element('button',undefined,'moment');
    if(r.items){
      item.classList.add('period');
      item.dataset.description=r.title+' · '+r.items.length+' recordings · '+fmt(r.seconds);
      item.setAttribute('aria-label','Open '+item.dataset.description);
      item.onclick=()=>{
        ranges.push({...r,offset:rail.scrollLeft,index:i});
        showTimeline();
        plot.querySelector('.range-nav button').focus({preventScroll:true});
      };
    }else{
      const row=data.rows[r.row];
      item.dataset.row=r.row;
      item.recording=r;
      item.setAttribute('aria-pressed','false');
      item.setAttribute('aria-controls','episode');
      item.setAttribute('aria-label',[row.code,row.name,day(r.date),r.name].filter(Boolean).join(' · '));
      item.onclick=()=>openEpisode(item,row,r);
      item.dataset.description=r.name;
      if(detail)item.title=r.name;
    }
    if(r===latest && r.date)item.classList.add('latest');
    const base=detail?(hasOutside?158:196):121;
    const H=detail?(hasOutside?296:226):(hasOutside?210:140);
    const sign=r.outside?1:-1;
    const h=detail?(hasOutside?34:38)+(hasOutside?44:72)*r.seconds/max:16+15*r.seconds/max;
    const y=base+sign*h;
    const label=r.items?r.items.length+' recordings ↗':(r.code||'')+(r.kind && r.kind!=='Other'?(r.code?' · ':'')+r.kind:'')||'Track '+(ordered.indexOf(r)+1);
    const pic=svg('svg',{viewBox:'0 0 222 '+H,'aria-hidden':'true',preserveAspectRatio:'none'});
    pic.append(svg('path',{d:'M0 17V'+(H-15),stroke:'#c2bfb5','stroke-width':.85}));

    pic.append(svg('text',{x:14,y:30,class:'day'},(r.title||day(r.date)).toUpperCase()));
    if(item.classList.contains('latest'))pic.append(svg('text',{x:203,y:30,class:'day','text-anchor':'end'},'LATEST'));
    const stroke=svg('g');
    for(let k=0;k<8;k++){
      const end=y+sign*k*.87;
      stroke.append(svg('path',{d:'M16 '+base+' C31 '+base+' 75 '+end+' 91 '+end+' H'+(205-k*.7),
        class:'thread',pathLength:1,opacity:.91-k*.047}));
    }
    stroke.append(svg('circle',{cx:16,cy:base,r:4.1,fill:'currentColor'}));
    pic.append(stroke);
    pic.append(svg('text',{x:203,y:y+(sign<0?-18:34),'text-anchor':'end',class:'take'},label));
    pic.append(svg('text',{x:203,y:y+(sign<0?-40:54),'text-anchor':'end',class:'length'},fmt(r.seconds).toUpperCase()));
    item.append(pic);rail.append(item);
  });
  const today=element('div',undefined,'today');
  today.append(element('small',day(new Date())),element(detail?'i':'span','Today'));
  if(dates.at(-1)===latest&&latest.date)rail.append(today);
  rail.onkeydown=e=>{
    if(!episode.hidden)return;
    if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
      e.preventDefault();
      const left=e.key==='ArrowLeft';
      if(e.target===rail)rail.scrollBy({left:left?-222:222,behavior:'instant'});
      else {
        const next=left?e.target.previousElementSibling:e.target.nextElementSibling;
        if(next?.matches('.moment'))next.focus();
      }
    }
  };
  return rail;
}
function rings(data){
  const area=element('div',undefined,'rings');
  const total=data.types.reduce((n,t)=>n+t.seconds,0);
  if(!total)return element('p','No durations available yet.');
  const pic=svg('svg',{viewBox:'0 0 300 300',class:'wheel',role:'img','aria-label':'Duration by recording type, device and file'});
  const list=element('div',undefined,'list');
  let offset=0;
  function arc(radius,width,from,seconds,colour){
    const len=seconds/total*100,cut=Math.min(len*.12,.34);
    pic.append(svg('circle',{cx:150,cy:150,r:radius,fill:'none',stroke:colour,'stroke-width':width,
      pathLength:100,'stroke-dasharray':(len-cut)+' '+(100-len+cut),'stroke-dashoffset':-from,transform:'rotate(-90 150 150)'}));
  }
  data.types.forEach(t=>{
    const col=t.kind==='studio'?'#f3f0e7':t.kind==='interview'?'#ff563b':t.colour;
    arc(95,49,offset,t.seconds,col);
    t.devices.forEach(group=>{
      arc(128,11,offset,group.reduce((a,b)=>a+b,0),col);
      for(const s of group){arc(143,9,offset,s,col);offset+=s/total*100}
    });
    const row=element('div',undefined,'key'),key=element('span');key.style.backgroundColor=col;
    row.append(key,element('span',t.label),element('b',fmt(t.seconds)));list.append(row);
  });
  pic.append(svg('text',{x:150,y:148,'text-anchor':'middle'},'TOTAL'),svg('text',{x:150,y:169,'text-anchor':'middle'},fmt(total)));
  area.append(pic,list);return area;
}
function showPlot(which){
  allEpisodes();
  const old=plot.querySelector('.rail');
  if(old)timelineOffset=old.scrollLeft;
  view=which;
  const dark=which==='types';
  board.classList.toggle('dark',dark);document.body.classList.toggle('dark',dark);
  send(dark?'ink':'red');
  plot.classList.toggle('timeline',!dark);
  for(const id of ['time','types'])byId(id).setAttribute('aria-pressed',String(which===id));
  if(dark){
    filterRows();
    byId('legend').textContent='Type  /  Device  /  File';
    plot.replaceChildren(rings(current));
  }else showTimeline(timelineOffset);
}
function episodeInfo(r,selected){
  const info=element('div',undefined,'info');
  const message=element('div',undefined,'finding');
  if(r.note)message.append(element('p',r.note));
  const recordings=r.recordings.length?r.recordings:r.files.map(name=>({name}));
  const counts=[];
  const documents=r.documents||(r.script?[r.script]:[]);
  if(documents.length)counts.push(documents.length+(documents.length===1?' document':' documents'));
  if(recordings.length)counts.push(recordings.length+(recordings.length===1?' recording':' recordings'));
  info.append(message);
  if(!counts.length){
    if(!r.note)message.append(element('p','No further details.'));
    return info;
  }
  info.append(element('span',counts.join(' · '),'file-count'));
  const table=element('table',undefined,'sources');
  table.setAttribute('aria-label','Project files');
  const header=table.createTHead().insertRow();
  for(const label of ['Source','File name','Type','Date','Duration']){
    const th=element('th',label,'mono');
    th.scope='col';
    header.append(th);
  }
  const body=table.createTBody();
  function addFile(label,name,type,date,duration){
    const row=body.insertRow();
    const th=element('th',label);
    th.scope='row';
    row.append(th);
    for(const text of [name,type,date,duration])row.insertCell().textContent=text;
    return row;
  }
  for(const name of documents)addFile('Document',name,r.kind==='documents'?'Document':'Script','–','–');
  recordings.forEach((track,index)=>{
    const label='Recording'+(recordings.length>1?' '+(index+1):'');
    const row=addFile(label,track.name,track.kind||'–',day(track.date),fmt(track.seconds));
    row.className='recording';
    if(track===selected)row.setAttribute('aria-current','true');
  });
  info.append(table);
  return info;
}

const episode=byId('episode'), listing=byId('listing'), sheet=byId('sheet');
let selectedMoment, overviewScroll, slide;
function slideSheet(from){
  slide?.cancel();
  if(reduce.matches||Math.abs(from)<1)return;
  slide=sheet.animate([{transform:'translateY('+from+'px)'},{transform:'translateY(0)'}],
    {duration:205,easing:'cubic-bezier(.16,.85,.23,1)'});
}
let returnTarget,returnView,returnOffset,returnPlot;
function allEpisodes(restore=false){
  if(episode.hidden)return;
  slide?.cancel();
  selectedMoment?.setAttribute('aria-pressed','false');
  board.classList.remove('single');
  byId('overview').inert=false;
  episode.hidden=true;
  listing.hidden=false;
  if(returnPlot){
    plot.replaceChildren(...returnPlot);
    returnPlot=null;
  }
  if(restore&&returnView==='types')showPlot('types');
  const rail=plot.querySelector('.rail');
  if(rail)rail.scrollLeft=returnOffset;
  window.scrollTo(0,overviewScroll);
  if(restore){
    returnTarget?.focus({preventScroll:true});
    slideSheet(-sheet.getBoundingClientRect().top);
  }
  selectedMoment=returnTarget=null;
}
function openEpisode(item,r,track,origin=item,rowIndex){
  if(!episode.hidden&&item===selectedMoment){allEpisodes(true);return}
  if(episode.hidden){
    returnTarget=origin;
    returnView=view;
    overviewScroll=window.scrollY;
    if(view!=='time')showPlot('time');
    if(rowIndex!==undefined){
      const source=returnView==='time'&&ranges.length?ranges.at(-1).items:ordered;
      track=source.findLast(t=>t.row===rowIndex);
    }
    returnOffset=plot.querySelector('.rail')?.scrollLeft||0;
    returnPlot=[...plot.children];
    const top=Math.max(0,sheet.getBoundingClientRect().top);
    listing.hidden=true;
    byId('overview').inert=true;
    episode.hidden=false;
    board.classList.add('single');
    slideSheet(top);
  }
  selectedMoment?.setAttribute('aria-pressed','false');
  // Use a small window around the selection. Swiping across its edge reveals more takes.
  if(!item||item.closest('.shallow')||!item.previousElementSibling||!item.nextElementSibling){
    const index=ordered.indexOf(track);
    const first=Math.max(0,index-detailLimit);
    const rail=strands(current,index<0?[]:ordered.slice(first,index+detailLimit+1),true);
    plot.replaceChildren(rail);
    item=index>=0?rail.children[index-first]:null;
  }
  selectedMoment=item;
  if(item){
    item.setAttribute('aria-pressed','true');
    const rail=item.parentElement;
    rail.scrollLeft=item.offsetLeft+(item.offsetWidth-rail.clientWidth)/2;
  }
  sheet.scrollTop=0;
  byId('episodeMeta').textContent=[current.title,r.code,day(track?.date||r.date),fmt(track?track.seconds:r.seconds)].filter(Boolean).join('  ·  ');
  const title=element('h3',r.name);
  title.id='episodeTitle';
  const heading=element('div',undefined,'episode-heading');
  heading.append(title,element('i',r.status));
  byId('episodeContent').replaceChildren(heading,episodeInfo(r,track));
}
byId('all').onclick=()=>allEpisodes(true);

function changeRecording(direction){
  if(!selectedMoment)return;
  const next=direction>0?selectedMoment.nextElementSibling:selectedMoment.previousElementSibling;
  if(!next?.matches('.moment'))return;
  const moveFocus=document.activeElement===selectedMoment;
  next.click();
  if(moveFocus)selectedMoment?.focus({preventScroll:true});
  if(!reduce.matches)byId('episodeContent').animate([
    {transform:'translateX('+(-direction*24)+'px)',opacity:.5},
    {transform:'translateX(0)',opacity:1}
  ],{duration:155,easing:'ease-out'});
}

function enableEpisodeSwipes(area){
  // On a Mac with natural scrolling, wheel deltas run opposite to finger motion.
  // Ignore momentum after one step until the gesture ends.
  let distance=0,last=-Infinity,locked=false,touch;
  area.addEventListener('wheel',e=>{
    if(e.ctrlKey||e.metaKey)return;
    const dx=e.shiftKey&&!e.deltaX?e.deltaY:e.deltaX;
    const dy=e.shiftKey&&!e.deltaX?0:e.deltaY;
    if(Math.abs(dx)<=Math.abs(dy)*1.4)return;
    if(e.cancelable)e.preventDefault();
    if(e.timeStamp-last>155){
      distance=0;
      locked=false;
    }
    last=e.timeStamp;
    if(locked)return;
    distance-=dx*(e.deltaMode===1?16:e.deltaMode===2?area.clientWidth:1);
    if(Math.abs(distance)>=45){
      locked=true;
      changeRecording(Math.sign(distance));
    }
  },{passive:false});
  area.addEventListener('touchstart',e=>{
    touch=e.touches.length===1?e.touches[0]:null;
  },{passive:true});
  area.addEventListener('touchcancel',()=>{touch=null});
  area.addEventListener('touchend',e=>{
    if(!touch)return;
    const end=e.changedTouches[0];
    const dx=end.clientX-touch.clientX,dy=end.clientY-touch.clientY;
    touch=null;
    if(Math.abs(dx)>=45&&Math.abs(dx)>Math.abs(dy)*1.4)changeRecording(Math.sign(dx));
  },{passive:true});
}
enableEpisodeSwipes(episode);

function episodeRow(r,index){
  const head=element('button',undefined,'row episode-row');
  for(const text of [r.code||r.marker||'–',r.name,day(r.date),fmt(r.seconds),r.status,'↗'])head.append(element('span',text));
  if(/^Check |^To review/.test(r.status))head.children[4].classList.add('review-status');
  head.lastChild.setAttribute('aria-hidden','true');
  head.setAttribute('aria-controls','episode');
  head.onclick=()=>{
    openEpisode(null,r,null,head,index);
    byId('all').focus({preventScroll:true});
  };
  return head;
}
function render(data){
  current=data;
  ordered=[...(data.timeline||data.rows.map((r,row)=>({...r,row})).filter(r=>r.count))].sort((a,b)=>(a.date||'').localeCompare(b.date||''));
  ranges=[];
  timelineOffset=undefined;
  plot.replaceChildren();
  for(const row of data.rows)row.recordings=[];
  for(const track of data.timeline||[])data.rows[track.row].recordings.push(track);
  const kinds=new Set(data.rows.map(row=>row.kind||(row.code?'episode':'recording')));
  const unit=kinds.size===1?[...kinds][0]:'group';
  const documents=unit==='documents', unassigned=unit==='unsorted';
  const noun=documents?'document':unassigned?'recording':unit;
  const count=documents?data.docs:unassigned?data.tracks:data.rows.length;
  const plural=noun+(count===1?'':'s');
  const heading=document.querySelector('.heading');
  heading.children[0].textContent=documents||unassigned?'Group':noun;
  heading.children[4].textContent=unit==='episode'||unit==='group'||documents?'Status':'Files';
  byId('all').textContent='← Back to project';
  for(const [i,row] of data.rows.entries()){
    row.marker=unit==='group'?(row.kind||'group'):String(row.number||i+1).padStart(2,'0');
  }
  byId('mode').textContent=data.cached?'Saved view':data.indexed?'Project overview':'Folder preview';
  byId('title').textContent=data.title;
  byId('total').textContent=count+' '+plural+'.';
  byId('stamp').textContent='Updated   '+data.stamp;
  byId('tracks').textContent=data.tracks+(data.tracks===1?' recording':' recordings')+' · '+fmt(data.rows.reduce((a,b)=>a+b.seconds,0));
  const rows=byId('rows');
  rows.replaceChildren(...data.rows.map(episodeRow));
  byId('foot').textContent=(data.indexed?'From your local avmapper archive.':'Preview based on filenames and metadata. No transcription or emails.')+
    ' Durations include every track.'+(data.unknown?' Unknown duration · '+data.unknown:'');
  swap(board);showPlot(view);
}
const drawer=byId('drawer'),undoBar=byId('projectUndo');
// Keep the snap area level with both folder questions as the window changes.
const chooser=start.querySelector('.chooser');
const projectGuide=new ResizeObserver(()=>{
  if(start.hidden||innerWidth<=670)return;
  const bounds=drawer.getBoundingClientRect();
  const top=chooser.getBoundingClientRect().top-bounds.top;
  const bottom=bounds.bottom-byId('audio').getBoundingClientRect().bottom;
  drawer.style.setProperty('--snap-top',Math.max(0,top)+'px');
  drawer.style.setProperty('--snap-bottom',Math.max(0,bottom)+'px');
});
for(const node of [drawer,chooser,byId('projects'),byId('audio')])projectGuide.observe(node);

let undoTimer;
function hideUndo(){
  clearTimeout(undoTimer);
  undoBar.hidden=true;
}
function offerUndo(){
  notice('');
  clearTimeout(undoTimer);
  undoBar.classList.remove('expiring');
  undoBar.hidden=false;
  undoTimer=setTimeout(function expire(){
    if(undoBar.matches(':focus-within,:hover'))undoTimer=setTimeout(expire,1000);
    else if(undoBar.classList.contains('expiring'))hideUndo();
    else{
      undoBar.classList.add('expiring');
      undoTimer=setTimeout(expire,400);
    }
  },6100);
}
byId('undoRemove').onclick=()=>{
  hideUndo();
  send('undoRemove');
};
function toggleDrawer(open,focus=true){
  notice('');
  hideUndo();
  if(open)drawer.scrollTop=0;
  drawer.inert=!open;
  drawer.toggleAttribute('inert',!open);
  byId('archive').setAttribute('aria-expanded',String(open));
  byId('photo').classList.toggle('show',open);
  if(focus){
    if(open)(byId('projects').querySelector('button')||byId('close')).focus({preventScroll:true});
    else byId('archive').focus({preventScroll:true});
  }
}
function listProjects(projects){
  const area=byId('projectList');
  area.replaceChildren();
  if(!projects.length)area.append(element('p','Pick a folder to get started.'));
  for(const p of projects){
    const row=element('button',undefined,'project');
    const heading=element('span',undefined,'project-name');
    heading.append(element('span',p.title),element('span','↗'));
    const info=element('span',undefined,'facts');
    const count=p.episodes===1?'1 episode':p.episodes+' episodes';
    const checks=p.checks===1?'1 to review':p.checks+' to review';
    if(!p.temporary)info.append(element('span',p.episodes?count:p.tracks+' recordings'));
    if(p.scanning)info.append(element('span','Scanning…','coral'));
    else if(p.failed)info.append(element('span','Check folders','coral'));
    else if(p.checks)info.append(element('span',checks,'coral'));
    else info.append(element('span',p.indexed?'Indexed':'Folder preview'));
    const entry=element('div',undefined,'project-entry');
    const remove=element('button','×','remove-project');
    remove.setAttribute('aria-label','Remove '+p.title+' from list');
    remove.title='Remove from list. Files stay on disk.';
    remove.onclick=()=>send('remove:'+p.key);
    row.append(heading,info);
    row.onclick=()=>send('project:'+p.key);
    const meta=element('div',undefined,'project-meta');
    if(p.temporary)meta.append(element('small','View progress'));
    else meta.append(element('small','Updated  '+p.stamp),remove);
    entry.append(row,meta);
    area.append(entry);
  }
}
byId('archive').onclick=()=>toggleDrawer(!byId('photo').classList.contains('show'));
byId('close').onclick=()=>toggleDrawer(false);
const driveEntry=byId('driveEntry'),driveLink=byId('driveLink');
function editDrive(open){
  notice('');
  driveEntry.hidden=!open;
  byId('docChoice').hidden=open;
  byId('drive').setAttribute('aria-expanded',String(open));
  if(open){
    toggleDrawer(false,false);
    driveLink.focus();
    driveLink.select();
  }else byId('drive').focus({preventScroll:true});
}
function folderId(value){
  try{
    const url=new URL(value.trim());
    if(url.origin!=='https://drive.google.com'||url.username||url.password)return;
    const id=url.pathname==='/open'?url.searchParams.get('id'):
      url.pathname.match(/^\/(?:drive\/(?:u\/\d+\/)?)?folders\/([\w-]+)\/?$/)?.[1];
    if(id&&/^[\w-]{10,256}$/.test(id))return id;
  }catch{}
}
function commitDrive(){
  const id=folderId(driveLink.value);
  if(!id){
    notice('Paste a Google Drive folder link.',3000);
    driveLink.focus();
    return false;
  }
  editDrive(false);
  send('drive:'+id);
  return true;
}
byId('driveError').querySelector('button').onclick=()=>notice('');
byId('drive').onclick=()=>editDrive(true);
byId('cancelDrive').onclick=()=>{driveLink.value='';editDrive(false)};
driveEntry.onsubmit=e=>{e.preventDefault();commitDrive()};
window.addEventListener('paste',e=>{
  if(start.hidden||!driveEntry.hidden||!drawer.inert)return;
  const value=e.clipboardData?.getData('text/plain')||'';
  if(!folderId(value))return;
  e.preventDefault();
  editDrive(true);
  driveLink.value=value;
});
function showFolderHint(){
  hideUndo();
  notice('');
  const hint=byId('folderHint');
  void hint.offsetWidth;
  hint.append('Choose a ',element('i','folder first.'));
  messageTimer=setTimeout(()=>hint.replaceChildren(),2600);
}
byId('cancelScan').onclick=()=>send('cancel');
byId('backgroundScan').onclick=()=>{
  if(document.body.classList.contains('red'))goHome(true);
  else send('background');
};
window.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!checking.hidden){send('cancel');return}
  if(!episode.hidden&&['ArrowLeft','ArrowRight'].includes(e.key)){
    e.preventDefault();
    changeRecording(e.key==='ArrowLeft'?-1:1);
    return;
  }
  if(e.key!=='Escape')return;
  if(!byId('driveError').hidden){notice('');return}
  if(!start.hidden&&byId('photo').classList.contains('show'))toggleDrawer(false);
  else if(!start.hidden&&!driveEntry.hidden)editDrive(false);
  else if(!episode.hidden)allEpisodes(true);
  else if(!board.hidden&&view==='time'&&ranges.length)backRange();
});
window.accept=(event,payload)=>{
  if(event==='projects')listProjects(payload);
  if(event==='openProjects')toggleDrawer(true,false);
  if(event==='removed')offerUndo();
  if(event==='folderNeeded')showFolderHint();
  if(event==='picked'){
    byId(payload.field).querySelector('small').textContent=payload.value;
    notice('');
  }
  if(event==='busy')busy(true);
  if(event==='cancelled')busy(false);
  if(event==='progress'&&!checking.hidden)showProgress(payload);
  if(event==='data'){busy(false);render(payload)}
  if(event==='driveError'){
    busy(false);
    byId('driveError').querySelector('span').textContent=payload;
    byId('driveError').hidden=false;
  }
  if(event==='error'){busy(false);notice(payload,4000)}
};
for(const id of ['docs','audio','scan','refresh'])byId(id).onclick=()=>{
  if(id==='scan'&&!driveEntry.hidden&&!commitDrive())return;
  if(id==='docs'||id==='audio')toggleDrawer(false,false);
  send(id);
};
function goHome(showProjects){
  allEpisodes();
  send('reset');busy(false);view='time';swap(start);document.body.classList.remove('dark');timelineOffset=undefined;plot.replaceChildren();
  for(const el of document.querySelectorAll('.choose small'))el.textContent='';
  driveLink.value='';
  if(!driveEntry.hidden)editDrive(false);
  toggleDrawer(showProjects,false);
}
byId('startHome').onclick=()=>toggleDrawer(false,false);
byId('home').onclick=()=>goHome(false);
byId('reset').onclick=()=>goHome(true);
for(const id of ['time','types'])byId(id).onclick=()=>{
  if(id!==view)showPlot(id);
  else if(id==='time'&&ranges.length){ranges=[];showTimeline()}
};
send('init');
