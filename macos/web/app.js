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
function strands(data,dates){
  if(!dates.length)return element('p','No audio found yet.');
  const latest=ordered.at(-1);
  const hasOutside=dates.some(r=>r.outside);
  const max=dates.reduce((m,r)=>Math.max(m,r.seconds),1);
  const rail=element('div',undefined,'rail');
  rail.classList.add('shallow');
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
      item.setAttribute('aria-controls','episode');
      item.setAttribute('aria-label',[row.code,row.name,day(r.date),r.name].filter(Boolean).join(' · '));
      item.onclick=()=>openEpisode(row,r,item);
      item.dataset.description=r.name;
    }
    if(r===latest && r.date)item.classList.add('latest');
    const base=121;
    const H=hasOutside?210:140;
    const sign=r.outside?1:-1;
    const h=16+15*r.seconds/max;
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
  today.append(element('small',day(new Date())),element('span','Today'));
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
  closeEpisode();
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
const episode=byId('episode'), listing=byId('listing');
let details=new Map(), exporting=false, waiting, opened, returnTarget, slide;

const clock=s=>{
  s=Math.max(0,Math.floor(s));
  const h=Math.floor(s/3600),rest=[Math.floor(s/60)%60,s%60].map(n=>String(n).padStart(2,'0')).join(':');
  return h?h+':'+rest:rest;
};
const icons={
  audio:'M3 10v4M7 6v12M11 3v18M15 8v8M19 5v14M22 10v4',
  video:'M3 6h12v12H3zM15 10.5l6-3.5v10l-6-3.5',
  document:'M6 2.5h8l4 4v15H6zM14 2.5v4h4M9 12h6M9 16h6'
};
function icon(name){
  const pic=svg('svg',{viewBox:'0 0 25 24','aria-hidden':'true'});
  pic.append(svg('path',{d:icons[name]}));
  return pic;
}
// A pale contour with every pause of the file, fine strokes of its average loudness on top.
function contour(peaks,strokes){
  const pic=svg('svg',{viewBox:'0 0 '+(peaks.length-1)+' 100',preserveAspectRatio:'none',class:'contour','aria-hidden':'true'});
  const edge=(list,sign)=>list.map(([x,p])=>x+' '+(50+sign*Math.max(.4,p*47)).toFixed(1)).join('L');
  const points=peaks.map((p,i)=>[i,p]);
  pic.append(svg('path',{class:'skin',d:'M'+edge(points,-1)+'L'+edge(points.reverse(),1)+'Z'}));
  const step=peaks.length/strokes;
  let lines='';
  for(let i=0;i<strokes;i++){
    const part=peaks.slice(Math.floor(i*step),Math.max(Math.floor(i*step)+1,Math.floor((i+1)*step)));
    const half=Math.max(.4,part.reduce((a,b)=>a+b,0)/part.length*30);
    lines+='M'+((i+.5)*step).toFixed(1)+' '+(50-half).toFixed(1)+'V'+(50+half).toFixed(1);
  }
  pic.append(svg('path',{class:'strokes',d:lines}));
  return pic;
}
function heading(text,side,alert){
  const row=element('div',undefined,'part-head');
  row.append(element('h3',text));
  if(side)row.append(element('span',side,alert?'accent':''));
  return row;
}

// Other files of the same session run in parallel. Everything else in the group is another take.
const sameSession=(a,b)=>a!==b&&!!a.session&&a.session===b.session;
// One entry per session, the shown track stands for its own.
function takesOf(track){
  const seen=new Set();
  return ordered.filter(t=>{
    if(t.row!==track.row||sameSession(t,track)||seen.has(t.session))return false;
    if(t.session)seen.add(t.session);
    return true;
  });
}
function takesAround(track){
  const all=takesOf(track);
  const at=all.indexOf(track),first=Math.max(0,Math.min(at-1,all.length-4));
  return all.slice(first,first+4).map((t,i)=>({track:t,number:first+i+1}));
}
function parallelTracks(track){return ordered.filter(t=>sameSession(t,track)).slice(0,6)}

// One request at a time. The next one is chosen from what is on screen, so quick swiping leaves no backlog.
function requestDetails(){
  if(waiting||!opened?.track)return;
  const needed=[opened.track,...parallelTracks(opened.track),...takesAround(opened.track).map(t=>t.track)];
  const next=needed.find(t=>t.id&&!details.has(t.id));
  if(!next)return;
  waiting=next.id;
  send('detail:'+next.id);
}
function receiveDetail(info){
  if(waiting===info.id)waiting=null;
  details.set(info.id,info);
  if(opened?.track){
    if(info.id===opened.track.id)fillFile();
    else{drawWave();drawTracks()}
  }
  requestDetails();
}

function closeEpisode(){
  if(episode.hidden)return;
  stopPlayback();
  slide?.cancel();
  board.classList.remove('single');
  for(const area of [byId('overview'),plot,listing])area.inert=false;
  episode.hidden=true;
  opened=null;
  send(view==='types'?'ink':'red');
  returnTarget?.focus({preventScroll:true});
  returnTarget=null;
}
function openEpisode(row,track,origin){
  if(episode.hidden){
    returnTarget=origin;
    for(const area of [byId('overview'),plot,listing])area.inert=true;
    episode.hidden=false;
    board.classList.add('single');
    send('red');
    if(!reduce.matches)slide=episode.animate([{transform:'translateY(40px)',opacity:0},{transform:'none',opacity:1}],
      {duration:205,easing:'cubic-bezier(.16,.85,.23,1)'});
    byId('all').focus({preventScroll:true});
  }
  stopPlayback();
  opened={row,track,time:0,playing:false};
  episode.scrollTop=0;
  byId('episodeMeta').textContent=[current.title,row.code,day(track?.date||row.date)].filter(t=>t&&t!=='–').join(' · ');
  byId('episodeTitle').textContent=row.name;
  fillFile();
  requestDetails();
}
const detailOf=track=>track&&details.get(track.id)||{};
// Four short lines at most: purpose, script, takes, state of the edit. Lines without evidence are left out.
function describe(row,info,number,total){
  const {track}=opened,lines=[...(info.about||[])];
  if(row.code&&number){
    const off=offScript(info).length,compared=info.segments?.some(s=>s[3]!=null);
    lines.push((total>1?'Take '+number+' of '+total:'Only take')+(!compared?'':off?', '+off+(off===1?' passage leaves':' passages leave')+' the script':', follows the script')+'.');
  }
  const together=parallelTracks(track||{}).length+1;
  if(together>1)lines[0]=(lines[0]||'Recording.').replace(/\.$/,'')+', one of '+together+' tracks recorded together.';
  const check=/^Check /.test(row.status)||!track;
  const stage=row.status==='Mastered'?'The episode is already mastered.':
    [row.status==='In edit'?'the episode is in edit':'',info.due?'final cut due '+day(info.due):''].filter(Boolean).join(', ');
  // The script line already says where the reading ended.
  const ended=info.about?.some(line=>line.includes('Ended after'));
  const note=info.next||(ended&&row.status==='Check takes'?'':row.note);
  const state=[info.state,check?note:stage&&stage[0].toUpperCase()+stage.slice(1).replace(/\.$/,'')+'.'].filter(Boolean).join(' ');
  if(state)lines.push(state);
  return lines;
}
function fillFile(){
  const {row,track}=opened,info=detailOf(track);
  const takes=track?takesAround(track):[];
  const total=track?takesOf(track).length:0;
  const number=takes.find(t=>t.track===track)?.number;
  byId('episodeStatus').classList.toggle('accent',/^Check /.test(row.status));
  byId('episodeStatus').textContent=[row.status,total>1?'Take '+number+' of '+total:''].filter(Boolean).join(' · ');
  byId('story').replaceChildren(...describe(row,info,number,total).map(t=>element('p',t)));
  drawFacts(info);
  drawFiles(info);
  drawWave();
  drawTracks();
  drawTranscript(info);
}
function drawFacts(info){
  const {row,track}=opened,area=byId('facts');
  area.replaceChildren(heading('Metadata & context'));
  // Until the details arrive, or for a view saved before they existed, show what the overview knows.
  const known=[['Recorded',day(track?.date||row.date)],['Duration',fmt(track?track.seconds:row.seconds)],['Type',track?.kind]].filter(([,v])=>v&&v!=='–');
  const rows=info.facts?.length?info.facts:known;
  if(!rows.length){area.append(element('p','No recording details yet.','quiet'));return}
  const list=element('dl');
  for(const [k,v] of rows){
    const value=element('dd',v);
    if(k==='Quality'&&parseInt(v)<=3)value.className='accent';
    list.append(element('dt',k),value);
  }
  area.append(list);
}
function openDocument(row,name){
  const id=row.links?.[name];
  return id&&(()=>send('open:'+id));
}
// The first files line up with the lanes in the middle column, like track heads in a DAW.
function drawFiles(info){
  const {row,track}=opened,area=byId('files');
  const heads=element('ul',undefined,'heads'),others=element('ul',undefined,'others');
  function add(list,kind,name,about,action,active){
    const item=element('li'),line=element(action?'button':'div',undefined,'file');
    const text=element('span');
    text.append(element('b',name),' – '+about);
    line.append(icon(kind),text);
    line.title=name;
    if(active)line.setAttribute('aria-current','true');
    if(action)line.onclick=action;
    item.append(line);
    list.append(item);
  }
  const addRecording=(list,t)=>add(list,t.video?'video':'audio',t.name,[t.video?'Camera sound':t.kind,fmt(t.seconds)].filter(v=>v&&v!=='–').join(', ')||'Recording',
    ()=>{if(t!==track)openEpisode(current.rows[t.row],t)},t===track);
  const addDocument=(list,name,about)=>{
    const open=openDocument(row,name);
    add(list,'document',name,about+(open?' ↗':''),open);
  };
  const tracks=track?[track,...parallelTracks(track)]:[];
  for(const t of tracks)addRecording(heads,t);
  if(row.script)addDocument(heads,row.script,'Script');
  for(const t of row.recordings)if(!tracks.includes(t))addRecording(others,t);
  if(!row.recordings.length)for(const name of row.files)add(others,'audio',name,'Recording');
  for(const name of row.documents||[])if(name!==row.script)addDocument(others,name,row.kind==='documents'?'Document':'Script');
  const count=heads.children.length+others.children.length;
  area.replaceChildren(heading('Related files'),element('div',count+(count===1?' file':' files'),'scale mono'),heads);
  if(others.children.length)area.append(others);
  const reason=info.assignment||(row.code?'Grouped by episode code '+row.code+'.':row.note);
  if(reason){
    const box=element('div',undefined,'assignment');
    box.append(element('b','Automatic assignment'),element('p',reason));
    area.append(box);
  }
}
function drawWave(){
  const {row,track}=opened,area=byId('wave');
  const focused=area.contains(document.activeElement)&&document.activeElement.classList.contains('active');
  area.replaceChildren();
  if(!track){area.append(element('p','No recording yet.','quiet'));return}
  const takes=takesAround(track),longest=Math.max(...takes.map(x=>x.track.seconds)),strip=element('div',undefined,'takes'),lane=element('div',undefined,'lane');
  for(const {track:t,number} of takes){
    const active=t===track,info=detailOf(t);
    const tab=element('button','Take '+number+(t.seconds?': '+fmt(t.seconds):''),'take-tab');
    tab.setAttribute('aria-pressed',String(active));
    tab.onclick=()=>{if(!active)openEpisode(row,t)};
    // A short pickup next to a long take still needs room for its label.
    const width=x=>Math.max(x.seconds,longest*.36)||1,share=width(t);
    const part=element('div',undefined,'part'+(active?' active':''));
    for(const node of [tab,part]){node.style.flexGrow=share}
    strip.append(tab);
    part.append(element('span',active?t.name:'','part-name'));
    if(info.peaks?.length)part.append(contour(info.peaks,Math.round(120*share/takes.reduce((a,x)=>a+width(x.track),0))));
    else part.append(element('p',info.error||(!t.id?'Refresh the project to load the waveform.':active?'Reading the waveform…':''),'quiet'));
    if(active)makeSeekable(part,t);
    else part.onclick=()=>openEpisode(row,t);
    lane.append(part);
  }
  area.append(strip,lane);
  placeCursor();
  if(focused)area.querySelector('.active').focus({preventScroll:true});
}
function makeSeekable(part,track){
  if(!track.seconds)return;
  part.tabIndex=0;
  part.setAttribute('role','slider');
  part.setAttribute('aria-label','Position in '+track.name);
  part.setAttribute('aria-valuemin',0);
  part.setAttribute('aria-valuemax',track.seconds);
  part.append(element('div',undefined,'cursor'));
  part.onclick=e=>{
    const box=part.getBoundingClientRect();
    seek((e.clientX-box.left)/box.width*track.seconds);
  };
  part.onkeydown=e=>{
    const step={ArrowLeft:-5,ArrowRight:5}[e.key];
    if(!step)return;
    e.preventDefault();
    e.stopPropagation();
    seek(opened.time+step);
  };
}
function receiveExport(info){
  exporting=!!info.busy;
  if(byId('aaf'))byId('aaf').disabled=exporting;
  if(info.busy)notice('Writing the AAF…');
  else if(info.error)notice(info.error,6000);
  else notice('AAF saved, '+info.saved+(info.saved===1?' track.':' tracks in sync.')+(info.clock?' Some positions are only estimated by clock.':''),6000);
}
// The Mac app plays the original. It reports the position, the view only follows.
function stopPlayback(){
  if(opened?.playing)send('pause');
}
function togglePlayback(){
  const {track,time,playing}=opened;
  const info=detailOf(track);
  if(!info.playable){
    if(info.error)notice(info.error,4000);
    return;
  }
  if(playing)send('pause');
  else send('play:'+track.id+':'+(time>=track.seconds-.5?0:time));
}
function receivePlayback(info){
  if(info.id!==opened?.track?.id)return;
  if(info.error)notice(info.error,4000);
  opened.playing=info.playing;
  if(info.time!==undefined)moveTo(info.time);
}
function seek(time){
  moveTo(time);
  if(opened.playing)send('play:'+opened.track.id+':'+opened.time);
}
function moveTo(time){
  opened.time=Math.max(0,Math.min(opened.track.seconds,time));
  placeCursor();
  const lines=[...byId('transcript').querySelectorAll('.line')];
  const line=lines.findLast(l=>l.start<=opened.time);
  if(line?.hasAttribute('aria-current'))return;
  for(const l of lines)l.toggleAttribute('aria-current',l===line);
  const list=byId('transcript').querySelector('.lines');
  if(line)list.scrollTo({top:line.offsetTop-list.offsetTop-list.clientHeight/3,behavior:reduce.matches?'instant':'smooth'});
}
function placeCursor(){
  const {track,time}=opened,share=track?.seconds?time/track.seconds:0;
  episode.style.setProperty('--at',share);
  const part=byId('wave').querySelector('.active[role=slider]');
  if(!part)return;
  part.setAttribute('aria-valuenow',Math.round(time));
  part.setAttribute('aria-valuetext',clock(time));
  const cursor=part.querySelector('.cursor');
  cursor.dataset.time=clock(time);
  cursor.classList.toggle('left',share>.8);
}
// The lanes share the session's time axis, so late starts, early stops and dropouts show at a glance.
function sessionAxis(track,info){
  const places=new Map((info.session||[]).map(p=>[p.id,p]));
  const tracks=[track,...parallelTracks(track)].map(t=>{
    const {offset=0,by='',part}=places.get(t.id)||{};
    return {track:t,start:offset,end:offset+t.seconds,by,part};
  });
  return {tracks,length:Math.max(...tracks.map(t=>t.end))};
}
const signs={sound:'',reference:'',device:'',clock:'≈ by clock','':'not synced'};
function drawTracks(){
  const {row,track}=opened,area=byId('lanes'),head=heading('Tracks');
  area.replaceChildren(head);
  if(!track?.seconds){area.append(element('p',track?'The duration is unknown.':'No recording yet.','quiet'));return}
  const info=detailOf(track),{tracks,length}=sessionAxis(track,info),scale=element('div',undefined,'scale mono');
  if(info.playable&&current.indexed){
    const save=element('button','Export AAF ↗');
    save.id='aaf';
    save.title='Save all tracks of this recording in sync';
    save.disabled=exporting;
    save.onclick=()=>send('aaf:'+track.id);
    head.append(save);
  }
  for(let i=0;i<5;i++)scale.append(element('span',clock(length*i/4)));
  area.append(scale);
  function lane(name,fill,cls=''){
    const line=element('div',undefined,'track '+cls),body=element('div',undefined,'track-body');
    line.setAttribute('role','group');
    line.setAttribute('aria-label',name);
    fill(body);
    line.append(element('span',name,'track-name'),body);
    area.append(line);
  }
  const place=(node,start,end)=>{
    node.style.left=start/length*100+'%';
    node.style.width=(end-start)/length*100+'%';
    return node;
  };
  const own=tracks[0].start,notes=[];
  episode.style.setProperty('--own',own/length);
  episode.style.setProperty('--share',track.seconds/length);
  for(const {track:t,start,end,by,part} of tracks){
    const several=tracks.length>1,d=detailOf(t),events=[];
    lane(t.name,body=>{
      const clip=place(element('div',undefined,'clip'),start,end);
      if(d.peaks?.length)clip.append(contour(d.peaks,Math.max(1,Math.round(150*(end-start)/length))));
      body.append(clip);
      const missing=(a,b,text)=>{
        const gap=place(element('div',undefined,'missing'),a,b);
        gap.title=text;
        body.append(gap);
      };
      if(!several||!info.session)return;
      if(start>=1){missing(0,start,'Not recording');events.push('starts at '+clock(start))}
      // A gated microphone is silent in every pause, so only stretches of 3 s without any signal count.
      const silent=d.silent||[];
      for(const [a,b] of silent)missing(start+a,start+b,'No signal '+clock(start+a)+' to '+clock(start+b));
      if(silent.length)events.push('no signal '+silent.slice(0,2).map(([a,b])=>clock(start+a)+'–'+clock(start+b)).join(', ')+(silent.length>2?' and '+(silent.length-2)+' more':''));
      if(length-end>=1){missing(end,length,'Not recording');events.push('stops at '+clock(end))}
      if(signs[by])body.append(element('span',signs[by],'sync-sign mono'));
    },t===track?'active':'');
    if(events.length)notes.push([t.name+(part?' (part '+part+')':''),events.join(', ')]);
  }
  if(row.script)drawScriptLane(row,track,info,own,lane,place);
  if(notes.length){
    const list=element('ul',undefined,'gaps');
    for(const [name,text] of notes){
      const item=element('li');
      item.append(element('b',name),' '+text);
      list.append(item);
    }
    area.append(list);
  }
}
function drawScriptLane(row,track,info,own,lane,place){
  const spoken=info.segments||[];
  lane(row.script,body=>{
    for(const [a,b] of runs(spoken.filter(s=>s[3])))body.append(place(element('i'),own+a,own+b));
    for(const [a] of offScript(info)){
      const node=place(element('button',undefined,'node'),own+a,own+a);
      node.setAttribute('aria-label','Off script at '+clock(a));
      node.title='Off script at '+clock(a);
      node.onclick=()=>seek(a);
      body.append(node);
    }
    if(!spoken.some(s=>s[3]!==null))body.append(element('span',details.has(track.id)?'Not compared with the script yet.':'','quiet lane-note'));
  });
}
// Neighbouring segments become one block, short breaths do not split it.
const runs=segments=>segments.reduce((out,[a,b])=>{
  if(out.length&&a-out.at(-1)[1]<1.5)out.at(-1)[1]=b;
  else out.push([a,b]);
  return out;
},[]);
const offScript=info=>runs((info.segments||[]).filter(s=>s[3]===false));
function drawTranscript(info){
  const {row,track}=opened,area=byId('transcript');
  const match=info.match!=null?Math.round(info.match*100)+'%':'';
  area.replaceChildren(heading(match||row.script?'Transcript & script match':'Transcript',match,info.match<.5));
  if(row.script){
    const open=openDocument(row,row.script),name=element(open?'button':'p',row.script+(open?' ↗':''),'quiet script-name');
    if(open)name.onclick=open;
    area.append(name);
  }
  const voices=info.voices||[];
  if(voices.length){
    const chips=element('div',undefined,'voices');
    for(const v of voices)chips.append(element('span',v));
    area.append(chips);
  }
  const lines=element('div',undefined,'lines');
  // Whisper cuts every few seconds. Join segments to readable paragraphs.
  const paragraphs=[];
  for(const [start,end,text] of info.segments||[]){
    const last=paragraphs.at(-1);
    if(last&&start-last.end<3&&(last.text.length<140||!/[.!?…]["“”»«]?$/.test(last.text))&&last.text.length<420){
      last.text+=' '+text;
      last.end=end;
    }else paragraphs.push({start,end,text});
  }
  for(const p of paragraphs){
    const line=element('button',undefined,'line'),head=element('span',undefined,'line-head');
    line.start=p.start;
    // Who speaks when is not stored yet, so only a single voice can be named per paragraph.
    if(voices.length===1)head.append(element('b',voices[0]),' ');
    head.append(element('span',clock(p.start),'time'));
    line.append(head,element('span',p.text));
    line.onclick=()=>seek(p.start);
    lines.append(line);
  }
  if(!paragraphs.length)lines.append(element('p',!track?'No recording yet.':!track.id?'Refresh the project to load the transcript.':
    details.has(track.id)?'No transcript yet.':'Reading the transcript…','quiet'));
  area.append(lines);
}
byId('all').onclick=()=>{closeEpisode();if(view!=='time')showPlot('time')};

function changeRecording(direction){
  const next=opened?.track&&ordered[ordered.indexOf(opened.track)+direction];
  if(!next)return;
  openEpisode(current.rows[next.row],next);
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
    const source=view==='time'&&ranges.length?ranges.at(-1).items:ordered;
    openEpisode(r,source.findLast(t=>t.row===index),head);
  };
  return head;
}
function render(data){
  closeEpisode();
  details=new Map();
  waiting=null;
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
  // Space always plays and stops here, Enter still presses the focused button.
  if(!episode.hidden&&e.key===' '){
    e.preventDefault();
    if(!e.repeat)togglePlayback();
    return;
  }
  if(e.key!=='Escape')return;
  if(!byId('driveError').hidden){notice('');return}
  if(!start.hidden&&byId('photo').classList.contains('show'))toggleDrawer(false);
  else if(!start.hidden&&!driveEntry.hidden)editDrive(false);
  else if(!episode.hidden)closeEpisode();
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
  if(event==='detail')receiveDetail(payload);
  if(event==='playback')receivePlayback(payload);
  if(event==='aaf')receiveExport(payload);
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
  closeEpisode();
  send('reset');busy(false);view='time';swap(start);document.body.classList.remove('dark');timelineOffset=undefined;plot.replaceChildren();
  for(const el of document.querySelectorAll('.choose small'))el.textContent='';
  driveLink.value='';
  if(!driveEntry.hidden)editDrive(false);
  toggleDrawer(showProjects,false);
}
byId('startHome').onclick=()=>toggleDrawer(false,false);
for(const id of ['home','fileHome'])byId(id).onclick=()=>goHome(false);
for(const id of ['reset','fileReset'])byId(id).onclick=()=>goHome(true);
byId('fileTypes').onclick=()=>{closeEpisode();if(view!=='types')showPlot('types')};
for(const id of ['time','types'])byId(id).onclick=()=>{
  if(id!==view)showPlot(id);
  else if(id==='time'&&ranges.length){ranges=[];showTimeline()}
};
send('init');
