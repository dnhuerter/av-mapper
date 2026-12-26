'use strict';
const byId=id=>document.getElementById(id);
const send=action=>window.webkit?.messageHandlers.av.postMessage(action);
const root=document.documentElement, start=byId('start'), board=byId('board'), plot=byId('plot');
let current, view='time', messageTimer;
const reduce=matchMedia('(prefers-reduced-motion: reduce)');
// Every length and position reads HH:MM:SS.
const clock=s=>{
  const sign=s<=-1?'−':'';
  s=Math.floor(Math.abs(s));
  return sign+[Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(n=>String(n).padStart(2,'0')).join(':');
};
const fmt=seconds=>seconds?clock(seconds):'–';
function day(s){
  if(!s)return '–';
  const date=s instanceof Date?s:new Date(s.slice(0,10)+'T12:00:00');
  return isNaN(date)?'–':date.toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric'});
}
function element(tag,text,cls){
  const n=document.createElement(tag); if(cls)n.className=cls;
  if(text!==undefined)n.textContent=text; return n;
}
// The last word in italics is the house style, from the start page to the smallest heading.
function accented(node,text){
  const [,start,last]=/^(.*\s)?(\S+)\s*$/s.exec(text)||[,'',text];
  node.replaceChildren(start||'',element('i',last));
  return node;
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
let timelineOffset, ordered=[], ranges=[], listed=[];

// Keep calendar boundaries intact. For a single day or undated files, number the files.
function periods(tracks){
  const distinct=new Set(tracks.map(r=>r.date?.slice(0,10)||''));
  let groups=[];
  if(distinct.size===1){
    const size=Math.ceil(tracks.length/4);
    for(let i=0;i<tracks.length;i+=size){
      const items=tracks.slice(i,i+size);
      const first=ordered.indexOf(items[0])+1;
      groups.push({items,title:'Files '+first+'–'+(first+items.length-1)});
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
  listed.forEach((row,i)=>{row.hidden=!!visible&&!visible.has(i)});
  const documents=rows.querySelector('details');
  if(documents)documents.hidden=!!visible;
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
    pic.append(svg('path',{d:'M0 17V'+(H-15),style:'stroke:var(--line)','stroke-width':.85}));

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
  }else{
    // Without a single date there is no timeline yet, only numbered files. The list says more.
    plot.hidden=!current.indexed&&ordered.length>0&&!ordered.some(track=>track.date);
    if(plot.hidden)byId('legend').textContent='';
    else showTimeline(timelineOffset);
  }
}
const episode=byId('episode'), listing=byId('listing');
let details=new Map(), exporting=false, waiting, opened, returnTarget, slide;

const icons={
  audio:'M3 10v4M7 6v12M11 3v18M15 8v8M19 5v14M22 10v4',
  video:'M3 6h12v12H3zM15 10.5l6-3.5v10l-6-3.5',
  document:'M6 2.5h8l4 4v15H6zM14 2.5v4h4M9 12h6M9 16h6',
  sound:'M6 2.5h8l4 4v15H6zM14 2.5v4h4M9 13v3M12 11v7M15 13v3'
};
function icon(name){
  const pic=svg('svg',{viewBox:'0 0 25 24','aria-hidden':'true'});
  pic.append(svg('path',{d:icons[name]}));
  return pic;
}
// One smooth shape for the loudness between two moments, given as shares of the recording. Slices and scale belong to
// the recording, not to the moment shown, so the shape stays the same while it moves.
const tops=new WeakMap();
function envelope(levels,points,from=0,to=1){
  const step=(to-from)*levels.length/points;
  const mean=k=>{
    const a=Math.floor(k*step+1e-6),b=Math.min(levels.length,Math.max(a+1,Math.floor((k+1)*step+1e-6)));
    let sum=0;
    for(let i=Math.max(0,a);i<b;i++)sum+=levels[i];
    return a>=0&&b>a?sum/(b-a):0;
  };
  let known=tops.get(levels);
  if(!known||Math.abs(known.step/step-1)>1e-6){
    const count=Math.max(1,Math.floor(levels.length/step)),jump=Math.max(1,Math.floor(count/2000)),some=[];
    for(let k=0;k<count;k+=jump)some.push(mean(k));
    // Averages of speech are far below its peaks. The floor keeps an empty recording from blowing up its noise.
    known={step,top:Math.max(some.sort((a,b)=>a-b)[Math.floor((some.length-1)*.98)],levels instanceof Uint8Array?15:.06)};
    tops.set(levels,known);
  }
  // Averages over seconds of leveled speech are a solid block, so they are cubed. Single words differ enough as they are.
  const power=1+2*Math.min(1,step/200),first=from*levels.length/step,line=[];
  for(let k=Math.floor(first)-1;k<=first+points+1;k++)
    line.push([+(k+.5-first).toFixed(3),Math.max(.7,Math.min(1,mean(k)/known.top)**power*32)]);
  const edge=(list,sign)=>list.map(([x,h],i)=>{
    const [nx,nh]=list[i+1]||[x,h],y=v=>(50+sign*v).toFixed(1);
    return 'Q'+x+' '+y(h)+' '+((x+nx)/2).toFixed(3)+' '+y((h+nh)/2);
  }).join('');
  const pic=svg('svg',{viewBox:'0 0 '+points+' 100',preserveAspectRatio:'none',class:'envelope','aria-hidden':'true'});
  pic.append(svg('path',{d:'M'+line[0][0]+' 50'+edge(line,-1)+'L'+line.at(-1)[0]+' 50'+edge(line.toReversed(),1)+'Z'}));
  return pic;
}
// When zoomed in, one window more on each side is drawn, so that moving only has to push the picture.
function windowed(levels,points,seconds,start){
  if(!opened.zoom)return envelope(levels,points,-start/seconds,(axisOf().full-start)/seconds);
  const [a,b]=opened.zoom,pic=envelope(levels,points*3,(2*a-b-start)/seconds,(2*b-a-start)/seconds);
  pic.classList.add('wide');
  return pic;
}
function heading(text,side,alert){
  const row=element('div',undefined,'part-head');
  row.append(accented(element('h3'),text));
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
// Each take reads the script from the start. Only parts of one recording continue each other and count as one take.
function readingsOf(track){
  const all=[];
  for(const t of takesOf(track)){
    const before=t.part>1&&all.findLast(parts=>parts.at(-1).part===t.part-1);
    if(before)before.push(t);
    else all.push([t]);
  }
  return all;
}
function takesAround(track){
  const all=readingsOf(track);
  const at=all.findIndex(parts=>parts.includes(track)),first=Math.max(0,Math.min(at-1,all.length-4));
  return all.slice(first,first+4).map((tracks,i)=>({tracks,number:first+i+1}));
}
function parallelTracks(track){return ordered.filter(t=>sameSession(t,track))}
// A recording of several tracks has the lanes to itself, they play together. A single one shares them with other takes,
// as long as there is room. The rest stays in the list of files.
function otherTakes(track){
  if(parallelTracks(track).length)return [];
  return takesAround(track).flatMap(x=>x.tracks).filter(t=>t!==track&&t.seconds).slice(0,3);
}
// The first line of the description already knows whether a take corrects an earlier one.
const kindOfTake=info=>/^(?:Complete )?(corrected|new)\b|^Short (correction)/i.exec(info.about?.[0]||'')?.slice(1).find(Boolean)?.toLowerCase().replace('new','new reading');
function takeName(track){
  const all=readingsOf(opened.track),at=all.findIndex(tracks=>tracks.some(t=>t===track||sameSession(t,track)));
  return [all.length>1&&at>=0&&'Take '+(at+1),track.part&&'Part '+track.part,kindOfTake(detailOf(track))].filter(Boolean).join(' · ');
}

// One request at a time. The next one is chosen from what is on screen, so quick swiping leaves no backlog.
function requestDetails(){
  if(waiting||!opened?.track)return;
  const needed=[opened.track,...parallelTracks(opened.track),...otherTakes(opened.track)];
  const next=needed.find(t=>t.id&&!details.has(t.id));
  if(!next)return;
  waiting=next.id;
  send('detail:'+next.id);
}
function receiveDetail(info){
  if(waiting===info.id)waiting=null;
  // One byte for every 10 ms.
  if(typeof info.peaks==='string')info.peaks=Uint8Array.from(atob(info.peaks),c=>c.charCodeAt(0));
  details.set(info.id,info);
  if(opened?.track){
    if(info.id===opened.track.id)fillFile();
    else{drawFiles(detailOf(opened.track));drawWave();drawTracks()}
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
  const before=opened;
  opened={row,track,time:0,playing:false,muted:new Set(),together:false};
  // Another track of the same recording shows the same stretch and moment, also when it started at another time.
  if(before?.track&&track&&sameSession(before.track,track)){
    const {tracks}=sessionAxis(before.track,detailOf(before.track));
    const time=tracks[0].start+before.time-tracks.find(t=>t.track===track).start;
    Object.assign(opened,{muted:before.muted,zoom:before.zoom,time:Math.max(0,Math.min(track.seconds||0,time))});
  }
  episode.scrollTop=0;
  byId('all').lastChild.textContent=current.title;
  byId('episodeMeta').textContent=[row.code,day(track?.date||row.date)].filter(t=>t&&t!=='–').join(' · ');
  accented(byId('episodeTitle'),row.name);
  fillFile();
  requestDetails();
}
const detailOf=track=>track&&details.get(track.id)||{};
// One statement per line: purpose, script, takes, state of the edit. Lines without evidence are left out.
function describe(row,info,number,total){
  const {track}=opened,lines=[...(info.about||[])];
  if(number&&(row.code||total>1)){
    const off=offScript(info).length,compared=info.segments?.some(s=>s[3]!=null);
    lines.push((total>1?'Take '+number+' of '+total:'Only take')+(!compared?'':off?', '+off+(off===1?' passage leaves':' passages leave')+' the script':', follows the script')+'.');
  }
  const together=parallelTracks(track||{}).length+1;
  if(together>1)lines[0]=(lines[0]||'Recording.').replace(/\.$/,'')+', one of '+together+' tracks recorded together.';
  const check=/^Check /.test(row.status)||!track;
  const stage=row.status==='Mastered'?'The episode is already mastered.':
    [row.status==='In edit'?'The episode is in edit':'',info.due?(row.status==='In edit'?'final':'Final')+' cut due '+day(info.due):''].filter(Boolean).join(', ');
  // The script line already says where the reading ended.
  const ended=info.about?.some(line=>line.includes('Ended after'));
  const note=ended&&row.status==='Check takes'?'':row.note;
  const said=lines.concat([row.status==='Mastered'?'':info.state,check?note:stage].filter(Boolean)).map((line,i)=>i?line.replace(/\.$/,''):line);
  // Mastered and in edit have their own sentence, the number of takes is there as well.
  if(!/^(Mastered|In edit|\d+ recordings?)$/.test(row.status))said.splice(1,0,row.status);
  return said;
}
function fillFile(){
  const {row,track}=opened,info=detailOf(track);
  const takes=track?takesAround(track):[];
  const total=track?readingsOf(track).length:0;
  const number=takes.find(t=>t.tracks.includes(track))?.number;
  byId('story').replaceChildren(...describe(row,info,number,total).map(t=>{
    const [,start,title]=/^(.* of )script: (?:S\d+E\d+ )?(.+)$/.exec(t)||[];
    const line=element('p',title===row.name?start+'the script':t);
    if(t===row.status&&/^Check /.test(t))line.className='accent';
    if(info.hint&&/ of script: |^Full recording/.test(t))line.title=info.hint;
    return line;
  }));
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
  const known=[['Recorded',day(track?.date||row.date)],['Type',track?.kind]];
  const length=['Length',track?track.seconds&&clock(track.seconds):fmt(row.seconds)];
  const rows=[length,...info.facts?.length?info.facts:known].filter(([,v])=>v&&v!=='–');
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
// Audio leads, cameras hang below, the first take on top. The files on the left are the heads of their lanes,
// so both share this order, and files without a lane follow below.
function laneTracks(track){
  if(!track?.seconds)return [];
  const shown=new Set([track,...parallelTracks(track),...otherTakes(track)]);
  return ordered.filter(t=>shown.has(t)).sort((a,b)=>!!a.video-!!b.video);
}
const isSheet=name=>/\.(csv|tsv|xlsx?|numbers|ods)$/i.test(name);
// What the head of a lane says below the name: when the device ran, where it dropped out, how sure the position is.
function trackState({track:t,start,end,by,part,other},info,base,length){
  const silent=detailOf(t).silent||[],synced=info.session&&opened.track.session;
  if(!synced||other)return [takeName(t),clock(t.seconds)].filter(Boolean).join(' · ');
  return [takeName(t),part&&'part '+part,Math.abs(start-base)>=1||Math.abs(length-end)>=1?clock(start-base)+'–'+clock(end-base):clock(t.seconds),
    silent.length&&'no signal '+silent.slice(0,2).map(([a,b])=>clock(start-base+a)+'–'+clock(start-base+b)).join(', ')+(silent.length>2?' and '+(silent.length-2)+' more':''),
    signs[by]].filter(Boolean).join(' · ');
}
function drawFiles(info){
  const {row,track}=opened,documents=byId('files'),recordings=byId('heads');
  const tracks=laneTracks(track),axis=track&&sessionAxis(track,info);
  const counts=new Map([[documents,0],[recordings,0]]),groups=new Map();
  documents.replaceChildren();
  recordings.replaceChildren();
  function add(area,group,kind,name,detail,action,active,state){
    if(!groups.has(group)){
      const list=element('ul');
      list.setAttribute('aria-label',group);
      groups.set(group,list);
      if(area===recordings)area.append(element('h4',group,'group-name mono'));
      area.append(list);
    }
    counts.set(area,counts.get(area)+1);
    const item=element('li'),line=element(action?'button':'div',undefined,'file');
    // Names often differ only at their end, so the middle is what gives way.
    const text=element('b'),cut=Math.max(0,name.length-14);
    text.append(element('span',name.slice(0,cut)),element('span',name.slice(cut)));
    line.append(icon(kind),text);
    if(state){
      line.classList.add('head');
      line.append(element('span',state,'state'));
    }
    if(detail)line.append(element('span',detail,'detail'));
    line.title=state?name+' · '+state:name;
    if(active)line.setAttribute('aria-current','true');
    if(action)line.onclick=action;
    item.append(line);
    groups.get(group).append(item);
  }
  const addDocument=(type,name)=>{
    const open=openDocument(row,name);
    add(documents,'Related files','document',name,type+(open?' ↗':''),open);
  };
  const rest=row.recordings.filter(t=>!tracks.includes(t)).sort((a,b)=>!!a.video-!!b.video);
  for(const t of [...tracks,...rest]){
    const place=tracks.includes(t)&&axis.tracks.find(x=>x.track===t);
    add(recordings,!place&&tracks.length?'More files':t.video?'Video':'Audio',t.video?'video':place||!tracks.length?'audio':'sound',t.name,place||!t.seconds?'':clock(t.seconds),
      ()=>{if(t!==track)openEpisode(current.rows[t.row],t)},t===track,place&&trackState(place,info,axis.base,axis.length));
  }
  const scripts=row.kind==='documents'?[]:[...new Set([row.script,...row.documents||[]])].filter(Boolean);
  for(const name of scripts)addDocument('Script',name);
  if(!row.recordings.length)for(const name of row.files)add(recordings,'Audio','audio',name,'');
  if(row.kind==='documents')for(const name of row.documents||[])addDocument(isSheet(name)?'Sheet':'Doc',name);
  for(const name of row.plans||[])addDocument('Plan',name);
  for(const [area,title] of [[documents,'Related files'],[recordings,'Audio & video']]){
    const count=counts.get(area);
    if(count)area.prepend(heading(title,count+(count===1?' file':' files')));
  }
}
function drawWave(){
  opened.drawn=opened.zoom;
  const {track}=opened,area=byId('wave');
  const focused=area.contains(document.activeElement)&&document.activeElement.classList.contains('active');
  area.replaceChildren();
  if(!track){area.append(element('p','No recording yet.','quiet'));return}
  const info=detailOf(track),strip=element('div',undefined,'takes'),lane=element('div',undefined,'lane');
  const part=element('div',undefined,'part active');
  strip.append(element('div',[takeName(track),clock(track.seconds)].filter(Boolean).join(' · '),'take-tab'));
  part.append(element('span',track.name,'part-name'));
  if(info.peaks?.length)part.append(opened.zoom?windowed(info.peaks,260,track.seconds,axisOf().start):envelope(info.peaks,260));
  else part.append(element('p',info.error||(!track.id?'Refresh the project to load the waveform.':'Reading the waveform…'),'quiet'));
  makeSeekable(part,track);
  lane.append(part);
  if(opened.zoom){
    const all=element('button','Show all','take-tab reset');
    all.onclick=()=>zoomTo(null);
    strip.append(all);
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
    const [a,b]=opened.zoom||[0,track.seconds],own=opened.zoom?axisOf().start:0;
    opened.together=false;
    seek(a+(e.clientX-box.left)/box.width*(b-a)-own);
    drawListening();
  };
  part.onkeydown=e=>{
    const way={ArrowLeft:-1,ArrowRight:1}[e.key],[a,b]=opened.zoom||[0,Infinity];
    if(!way)return;
    e.preventDefault();
    e.stopPropagation();
    seek(opened.time+way*Math.min(5,(b-a)/20));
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
  if(playing)return send('pause');
  moveTo(time);
  opened.follow={};
  startPlayer(time>=track.seconds-.5?0:time);
}
// The shown file alone, or all synced tracks of the recording, each with its start relative to the shown one.
function startPlayer(time){
  const {track,together}=opened,{tracks}=sessionAxis(track,detailOf(track));
  const others=together?tracks.filter(t=>t.track!==track&&isTogether(t)&&detailOf(t.track).playable):[];
  sendMuted();
  send(['play',track.id,time,...others.map(t=>t.track.id+'@'+(t.start-tracks[0].start))].join(':'));
}
const isTogether=t=>!t.other&&!!t.by;
const sendMuted=()=>send('mute:'+(opened.together?[...opened.muted].join(','):''));
// A click on the tracks chooses all of them and plays them from there. Where the shown one has no sound, another takes over.
function playTogether(time){
  const {tracks}=sessionAxis(opened.track,detailOf(opened.track)),has=t=>t.start<=time&&time<t.end;
  const lead=has(tracks[0])?tracks[0]:tracks.find(t=>isTogether(t)&&has(t))||tracks[0];
  if(lead!==tracks[0])openEpisode(opened.row,lead.track);
  opened.together=true;
  seek(time-lead.start);
  if(!opened.playing)startPlayer(opened.time);
}
// The frame shows what is chosen, the waveform above or all tracks that belong together. It is red while that plays.
function drawListening(){
  const on=opened.together&&!!byId('lanes').querySelector('.partner');
  episode.classList.toggle('together',on);
  episode.classList.toggle('alone',!on);
  episode.classList.toggle('playing',!!opened.playing);
}
function receivePlayback(info){
  if(info.id!==opened?.track?.id)return;
  if(info.error)notice(info.error,4000);
  opened.playing=info.playing;
  drawListening();
  // At its end the player starts over at 0, the line stays where the recording ended.
  if(!info.playing&&!info.time&&opened.time>opened.track.seconds-1)info.time=opened.track.seconds;
  if(info.time===undefined)return;
  // Ten reports a second would jerk, so the frames in between count on and only drift is corrected.
  const at=performance.now(),run=opened.run,shown=run?run.time+(at-run.at)/1000:info.time,off=info.time-shown;
  const time=info.playing&&Math.abs(off)<.25?shown+off*.1:info.time;
  opened.run=info.playing?{time,at}:null;
  moveTo(time,!!opened.follow);
  glide();
}
let frame;
function glide(){
  if(opened?.run)frame??=requestAnimationFrame(()=>{
    frame=undefined;
    const run=opened?.run;
    if(!run)return;
    opened.time=Math.min(opened.track.seconds,run.time+Math.min(500,Math.max(0,performance.now()-run.at))/1000);
    center();
    placeCursor();
    glide();
  });
}
// The line stays in the middle and the recording runs below it, until someone scrolls away.
function center(){
  const {follow,zoom}=opened;
  if(!follow||!zoom)return;
  const {start}=axisOf(),size=zoom[1]-zoom[0];
  const target=inside(start+opened.time-size/2,size);
  follow.lag=follow.lag===undefined?(reduce.matches?0:zoom[0]-target):Math.abs(follow.lag)<size/1000?0:follow.lag*.85;
  windowAt(target+follow.lag,size);
}
function seek(time){
  opened.run=null;
  opened.follow={};
  moveTo(time);
  if(opened.playing)startPlayer(opened.time);
}
function inView(){
  const now=axisOf().start+opened.time,[a,b]=opened.zoom||[0,Infinity];
  return now>=a&&now<=b;
}
function turnPage(){
  if(inView())return;
  const [a,b]=opened.zoom;
  windowAt(axisOf().start+opened.time-(b-a)*.1,b-a);
}
function moveTo(time,follow=true){
  opened.time=Math.max(0,Math.min(opened.track.seconds,time));
  if(follow)turnPage();
  placeCursor();
  const lines=[...byId('transcript').querySelectorAll('.line')];
  const line=lines.findLast(l=>l.start<=opened.time);
  if(line?.hasAttribute('aria-current'))return;
  for(const l of lines)l.toggleAttribute('aria-current',l===line);
  if(follow)showText(opened.time,reduce.matches?'instant':'smooth');
}
function showText(time,behavior='instant'){
  const list=byId('transcript').querySelector('.lines'),line=[...list.querySelectorAll('.line')].findLast(l=>l.start<=time);
  if(line)list.scrollTo({top:line.offsetTop-list.offsetTop-list.clientHeight/3,behavior});
}
function placeCursor(){
  const {track,time,zoom}=opened;
  if(!track?.seconds)return;
  const {start,full}=axisOf(),[a,b]=zoom||[0,full],line=(start+time-a)/(b-a),share=zoom?line:time/track.seconds;
  // Set where they are used, a change on the whole page would restyle every transcript line on each frame.
  byId('wave').style.setProperty('--at',share);
  byId('lanes').style.setProperty('--now',line);
  const shift=zoom&&opened.drawn?(opened.drawn[0]-a)/(b-a):0;
  for(const id of ['wave','lanes'])byId(id).style.setProperty('--shift',shift);
  if(zoom)[...byId('lanes').querySelectorAll('.scale span')].forEach((mark,i)=>{
    const text=exact(a+(b-a)*i/4);
    if(mark.textContent!==text)mark.textContent=text;
  });
  const part=byId('wave').querySelector('.active[role=slider]');
  if(!part)return;
  part.setAttribute('aria-valuenow',Math.round(time));
  part.setAttribute('aria-valuetext',clock(time));
  const cursor=part.querySelector('.cursor');
  cursor.dataset.time=exact(time);
  cursor.hidden=share<=0||share>1;
  cursor.classList.toggle('left',share>.8);
}
// The lanes share the session's time axis, so late starts, early stops and dropouts show at a glance.
function sessionAxis(track,info){
  const places=new Map((info.session||[]).map(p=>[p.id,p]));
  // Every take starts at 0. Only a part starts where the part before it ends.
  const readings=readingsOf(track);
  const startOf=t=>{
    const parts=readings.find(tracks=>tracks.includes(t));
    return parts.slice(0,parts.indexOf(t)).reduce((sum,x)=>sum+x.seconds,0);
  };
  const base=startOf(track);
  const tracks=[track,...parallelTracks(track)].map(t=>{
    // A folder that was only opened has no session data yet. There, tracks belong together only on one device.
    const {offset=0,by=current.indexed?'':'device',part}=places.get(t.id)||{};
    return {track:t,start:base+offset,end:base+offset+t.seconds,by,part};
  });
  // The sound sets the axis. A camera that ran before or after it is cut there.
  const sound=tracks.filter(t=>!t.track.video),length=Math.max(...(sound.length?sound:tracks).map(t=>t.end));
  for(const t of otherTakes(track))tracks.push({track:t,start:startOf(t),end:startOf(t)+t.seconds,other:true});
  return {tracks,base,length,full:Math.max(length,...tracks.filter(t=>t.other).map(t=>t.end))};
}
function axisOf(){
  const {tracks,length,full}=sessionAxis(opened.track,detailOf(opened.track));
  return {start:tracks[0].start,length,full};
}
// Zoom shows the same stretch in the waveform, the tracks, the markers and the time scale.
let redraw;
function zoomTo(range){
  opened.zoom=range;
  redraw??=requestAnimationFrame(()=>{
    redraw=undefined;
    if(!opened?.track)return;
    drawWave();
    drawTracks();
    placeCursor();
  });
}
// Below 20 seconds the time scale needs tenths.
function exact(time){
  const [a,b]=opened.zoom||[0,Infinity];
  return clock(time)+(b-a<20?'.'+Math.floor(Math.abs(time)%1*10):'');
}
// The visible stretch stays on the axis, or on the shown file where a camera runs beyond it.
function inside(from,size){
  const {start,length}=axisOf();
  return Math.max(Math.min(0,start),Math.min(Math.max(length,start+opened.track.seconds)-size,from));
}
function windowAt(start,size){
  const {length}=axisOf();
  size=Math.max(Math.min(2,length),size);
  if(size>=length*.995)return zoomTo(null);
  start=inside(start,size);
  const drawn=opened.drawn;
  if(drawn&&!redraw&&Math.abs((drawn[1]-drawn[0])/size-1)<1e-6&&Math.abs(start-drawn[0])<size*.95){
    opened.zoom=[start,start+size];
    placeCursor();
  }else zoomTo([start,start+size]);
}
// Zooming aims at the line, wherever the pointer is: it moves to the middle and comes back into view after scrolling away.
function zoomAt(factor){
  const {start,length}=axisOf(),[a,b]=opened.zoom||[0,length],size=Math.max(2,(b-a)/factor),now=start+opened.time;
  const share=Math.max(.02,Math.min(.98,(now-a)/(b-a)));
  opened.follow={};
  windowAt(now-size*(.5+(share-.5)/Math.max(1,factor)),size);
  showText(opened.time);
}
// Browsers report a trackpad pinch as a wheel event with ctrlKey, the Mac shell sends the same.
function enableZoom(area){
  area.addEventListener('wheel',e=>{
    if(e.ctrlKey){
      e.preventDefault();
      e.stopPropagation();
    }
    if(!opened?.track?.seconds)return;
    if(e.ctrlKey)return zoomAt(Math.exp(-e.deltaY/100));
    // The track list and narrow pages scroll up and down themselves.
    const sideways=e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY);
    if(!sideways&&(area.id!=='wave'||innerWidth<=1000))return;
    e.preventDefault();
    const by=(Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.deltaY)*(e.deltaMode===1?16:1)/area.clientWidth;
    if(!opened.zoom){
      // Nothing to move here, so the position moves. A running playback stays where it is.
      if(!opened.playing)moveTo(opened.time+by/4*opened.track.seconds);
      return;
    }
    const [a,b]=opened.zoom;
    opened.follow=null;
    windowAt(a+by*(b-a),b-a);
    showText((opened.zoom[0]+opened.zoom[1])/2-axisOf().start);
  },{passive:false});
}
for(const id of ['wave','lanes'])enableZoom(byId(id));
const signs={sound:'',reference:'',device:'',clock:'≈ by clock','':'not synced'};
function drawTracks(){
  const {row,track}=opened,area=byId('lanes'),head=heading('Tracks');
  area.replaceChildren(head);
  if(!track?.seconds){area.append(element('p',track?'The duration is unknown.':'No recording yet.','quiet'));return}
  const info=detailOf(track),{tracks,base,length,full}=sessionAxis(track,info),[from,to]=opened.zoom||[0,full],scale=element('div',undefined,'scale mono');
  if(info.playable&&current.indexed){
    const take=/^Take \d+/.exec(takeName(track))?.[0],count=tracks.filter(t=>!t.other).length,number=count+(count===1?' track':' tracks');
    const save=element('button','Export '+(!take?number:take+(count>1?', '+number:''))+' (AAF) ↗');
    save.id='aaf';
    save.title='Save the tracks of the selected take in sync as one file, with their audio';
    save.disabled=exporting;
    save.onclick=()=>send('aaf:'+track.id);
    head.append(save);
  }
  for(let i=0;i<5;i++)scale.append(element('span',exact(from+(to-from)*i/4)));
  area.append(scale);
  function lane(name,fill,cls='',other,sound,together){
    const line=element('div',undefined,'track '+cls),body=element('div',undefined,'track-body');
    line.setAttribute('role','group');
    line.setAttribute('aria-label',name);
    const slide=element('div',undefined,'slide');
    body.append(slide);
    fill(slide,body);
    body.onclick=e=>{
      if(e.target.closest('button'))return;
      const box=body.getBoundingClientRect(),[a,b]=opened.zoom||[0,full],time=a+(e.clientX-box.left)/box.width*(b-a);
      if(together)return playTogether(time);
      if(other)openEpisode(row,other.track);
      seek(time-(other||tracks[0]).start);
    };
    if(together){
      body.title='Click to hear all tracks together';
      if(!area.querySelector('[role=button]')){
        body.tabIndex=0;
        body.setAttribute('role','button');
        body.setAttribute('aria-label','Hear all tracks together');
        body.onkeydown=e=>{if(e.key==='Enter'&&e.target===body)playTogether(own+opened.time)};
      }
    }
    if(sound){
      const mute=element('button','M','mute mono');
      mute.title='Mute this track';
      mute.setAttribute('aria-label','Mute '+name);
      mute.setAttribute('aria-pressed',opened.muted.has(sound));
      mute.onclick=()=>{
        if(!opened.muted.delete(sound))opened.muted.add(sound);
        mute.setAttribute('aria-pressed',opened.muted.has(sound));
        sendMuted();
      };
      body.append(mute);
    }
    line.append(element('div',name,'track-head'),body);
    area.append(line);
  }
  const place=(node,start,end)=>{
    node.style.left=(start-from)/(to-from)*100+'%';
    node.style.width=(end-start)/(to-from)*100+'%';
    return node;
  };
  const own=tracks[0].start,order=laneTracks(track),several=isTogether(tracks[0])&&tracks.filter(isTogether).length>1;
  let audio=false;
  for(const x of tracks.toSorted((a,b)=>order.indexOf(a.track)-order.indexOf(b.track))){
    const {track:t,start,end,other}=x,d=detailOf(t);
    lane(t.name,slide=>{
      // The box is as long as its recording, like a region in a DAW. Nothing is drawn before its start or after its end.
      slide.append(place(element('div',undefined,'region'),start,end));
      const clip=element('div',undefined,'clip'),at=time=>(time-from)/(to-from)*100;
      clip.style.clipPath='inset(0 '+(100-at(end))+'% 0 '+at(start)+'%)';
      if(d.peaks?.length)clip.append(windowed(d.peaks,260,t.seconds,start));
      slide.append(clip);
      const missing=(a,b,text)=>{
        const gap=place(element('div',undefined,'missing'),a,b);
        gap.title=text;
        slide.append(gap);
      };
      if(other||tracks.filter(t=>!t.other).length<2||!info.session)return;
      // A gated microphone is silent in every pause, so only stretches of 3 s without any signal count.
      for(const [a,b] of d.silent||[])missing(start+a,start+b,'No signal '+clock(start-base+a)+' to '+clock(start-base+b));
    },(t===track?'active':'')+(several&&isTogether(x)?' partner':'')+(audio&&t.video?' group':''),other&&x,several&&isTogether(x)&&detailOf(t).playable&&t.id,several&&info.playable&&isTogether(x));
    audio=!t.video;
  }
  if(row.script){
    drawScriptLane(row,track,info,own,lane,place);
    const count=offScript(info).length;
    if(count)area.append(offScriptNote(count,info));
  }
  const partner=line=>line?.classList.contains('partner');
  for(const line of area.querySelectorAll('.partner')){
    line.classList.toggle('first',!partner(line.previousElementSibling));
    line.classList.toggle('last',!partner(line.nextElementSibling));
  }
  drawListening();
}
function drawScriptLane(row,track,info,own,lane,place){
  const spoken=info.segments||[];
  lane(row.script,(slide,body)=>{
    for(const [a,b] of runs(spoken.filter(s=>s[3])))slide.append(place(element('i'),own+a,own+b));
    for(const [a,b] of offScript(info)){
      const node=place(element('button',undefined,'node'),own+a,own+a);
      const said=spoken.filter(s=>s[0]>=a&&s[1]<=b).map(s=>s[2]).join(' ');
      const reason=clock(a)+' – said, but not in the script: “'+(said.length>110?said.slice(0,110).trimEnd()+' …':said)+'”';
      node.setAttribute('aria-label',reason);
      const show=()=>{byId('offScript').lastChild.textContent=reason};
      node.onmouseenter=node.onfocus=show;
      node.onclick=()=>{seek(a);show()};
      slide.append(node);
    }
    if(!spoken.some(s=>s[3]!==null))body.append(element('span',details.has(track.id)?'Not compared with the script yet.':'','quiet lane-note'));
  },'script');
}
function offScriptNote(count,info){
  const note=element('button',undefined,'off-note');
  note.id='offScript';
  note.append(element('span',undefined,'dot'),element('span',count+(count===1?' passage leaves':' passages leave')+' the script. Click for the next one.'));
  note.onclick=()=>{
    const passages=offScript(info);
    seek((passages.find(([a])=>a>opened.time+.1)||passages[0])[0]);
  };
  return note;
}
// Neighbouring segments become one block, short breaths do not split it.
const runs=segments=>segments.reduce((out,[a,b])=>{
  if(out.length&&a-out.at(-1)[1]<1.5)out.at(-1)[1]=b;
  else out.push([a,b]);
  return out;
},[]);
const offScript=info=>runs((info.segments||[]).filter(s=>s[3]===false));
// Only for transcripts without word times, see word_times.py: they store when a passage of a few seconds starts and ends.
// Inside it a word is placed by its share of the letters, counted over the stretches with sound, so that pauses do not
// push it away. About half a second off.
function wordTime({peaks},start,end,share){
  const heard=peaks instanceof Uint8Array?peaks.subarray(Math.round(start*100),Math.round(end*100)):[];
  const floor=heard.reduce((a,b)=>Math.max(a,b),0)*.08,sound=heard.reduce((n,p)=>n+(p>floor),0);
  if(!sound||!share)return start+(end-start)*share;
  let passed=0;
  return start+heard.findIndex(p=>p>floor&&passed++>=share*sound)/100;
}
function drawTranscript(info){
  const {row,track}=opened,area=byId('transcript');
  // No percentage here: the script line in the middle already says how much is read.
  area.replaceChildren(heading(info.match!=null||row.script?'Transcript & script match':'Transcript'));
  if(row.script){
    const open=openDocument(row,row.script),name=element(open?'button':'p',row.script+(open?' ↗':''),'quiet script-name');
    if(open)name.onclick=open;
    area.append(name);
  }
  const voices=info.voices||[];
  if(voices.length>1){
    const chips=element('div',undefined,'voices');
    for(const v of voices)chips.append(element('span',v));
    area.append(chips);
  }
  const lines=element('div',undefined,'lines');
  // Whisper cuts every few seconds. Join segments to readable paragraphs.
  const paragraphs=[];
  for(const segment of info.segments||[]){
    const [start,end,text]=segment;
    const last=paragraphs.at(-1);
    if(last&&start-last.end<3&&(last.text.length<140||!/[.!?…]["“”»«]?$/.test(last.text))&&last.text.length<420){
      last.text+=' '+text;
      last.end=end;
      last.parts.push(segment);
    }else paragraphs.push({start,end,text,parts:[segment]});
  }
  for(const p of paragraphs){
    const line=element('button',undefined,'line'),head=element('span',undefined,'line-head');
    line.start=p.start;
    // Who speaks when is not stored yet, so only a single voice can be named per paragraph.
    if(voices.length===1)head.append(element('b',voices[0]),' ');
    head.append(element('span',clock(p.start),'time'));
    const words=element('span');
    for(const [start,end,text,match,starts=[]] of p.parts){
      const passage=element('span',undefined,match===false?'off':'');
      if(match===false)passage.title='Not in the script';
      for(const [n,{0:said,index}] of [...text.matchAll(/\S+/g)].entries()){
        const word=element('span',said,'word');
        word.time=()=>starts[n]??wordTime(info,start,end,index/text.length);
        passage.append(index?' ':'',word);
      }
      words.append(words.childNodes.length?' ':'',passage);
    }
    line.append(head,words);
    line.onclick=e=>seek(e.target.time?.()??p.start);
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
// Recordings come first. Episodes that only have documents so far fold into one line below them.
function listRows(main,documents){
  const nodes=list=>list.map(row=>listed[current.rows.indexOf(row)]);
  const rows=byId('rows');
  listed=current.rows.map(episodeRow);
  rows.replaceChildren(...nodes(main));
  if(!documents.length)return;
  const fold=element('details');
  fold.append(element('summary',documents.length+(documents.length===1?' episode':' episodes')+' with documents only'),...nodes(documents));
  rows.append(fold);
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
  let main=data.rows.filter(row=>row.status!=='Documents only');
  if(!main.length)main=data.rows;
  const kinds=new Set(main.map(row=>row.kind||(row.code?'episode':'recording')));
  const unit=kinds.size===1?[...kinds][0]:'group';
  const documents=unit==='documents', unassigned=unit==='unsorted';
  const noun=documents?'document':unassigned?'recording':unit;
  const count=documents?data.docs:unassigned?data.tracks:unit==='episode'?data.rows.length:main.length;
  const plural=noun+(count===1?'':'s');
  const heading=document.querySelector('.heading');
  heading.children[0].textContent=documents||unassigned?'Group':noun;
  heading.children[4].textContent=unit==='episode'||unit==='group'||documents?'Status':'Files';
  for(const [i,row] of main.entries()){
    row.marker=unit==='group'?(row.kind||'group'):String(row.number||i+1).padStart(2,'0');
  }
  byId('mode').textContent=data.cached?'Saved view':data.indexed?'Project overview':'Folder preview';
  accented(byId('title'),data.title);
  byId('total').textContent=count+' '+plural+'.';
  byId('stamp').textContent='Updated   '+data.stamp;
  byId('tracks').textContent=data.tracks+(data.tracks===1?' recording':' recordings')+' · '+fmt(data.rows.reduce((a,b)=>a+b.seconds,0));
  showState({});
  listRows(main,data.rows.filter(row=>!main.includes(row)));
  byId('foot').textContent=(data.indexed?'From your local takemap archive.':'Preview based on filenames and metadata.')+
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
  drawer.style.setProperty('--snap-top',Math.max(0,top)+'px');
});
for(const node of [drawer,chooser,byId('projects')])projectGuide.observe(node);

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
  // The window frame above the page: dark over the full list, cream over the start page.
  send(open&&hasProjects()&&root.classList.contains('night')?'ink':'cream');
  if(focus){
    if(open)(byId('projects').querySelector('button')||byId('close')).focus({preventScroll:true});
    else byId('archive').focus({preventScroll:true});
  }
}
// Rough on purpose, to plan the day with. Until the speed is measured, 8 minutes of audio per minute of work count.
// The recording in work counts by the time spent on it, at most up to nearly its average length.
function audioDone({seconds,heard=0,speed=8,since=0,done=0,total}){
  const all=seconds||(done?heard/done*total:0);  // Drive does not tell the lengths
  if(!all)return {all};
  const rest=Math.max(0,all-heard);
  const now=all-rest+(done<total?Math.min(since*speed,.95*rest/(total-done)):0);
  return {all,now,share:Math.min(.99,now/all)};
}
function timeLeft(state){
  const {all,now}=audioDone(state),{speed}=state;
  if(!all)return '';
  const minutes=(all-now)/(speed||8)/60,hours=minutes/60;
  const text=minutes<10?'a few minutes left':minutes<55?'about '+Math.ceil(minutes/5)*5+' min left':
    'about '+(hours<3?Math.round(hours*2)/2:Math.round(hours))+' h left';
  return text+(speed?'':', first guess');
}
// After the transcripts. How long it takes is only known once a few recordings are measured, so there is no first guess.
function stepOf(step){
  const {name,done,total,speed}=step,count=done+' of '+total;
  if(name==='sorting')return ['Sorting '+total+(total===1?' recording':' recordings')+' · last step','Everything is read. I’m sorting '+(total===1?'the recording':'the '+total+' recordings')+' now, the last step.','stopTranscribing','Stop'];
  if(name==='documents')return ['Reading documents '+count,'The transcripts are done. Reading documents '+count+', then I check the sound.','stopTranscribing','Stop'];
  const percent=speed?'~'+Math.round(audioDone(step).share*100)+'%':'',left=speed?timeLeft(step):'';
  return [['Checking the sound '+count,percent,left].filter(Boolean).join(' · '),'The transcripts are done. Checking the sound '+count+(percent&&' ('+percent+')')+(left&&', '+left)+', then I sort the recordings.','stopTranscribing','Stop'];
}
// Each moment between the file search and the finished project: a word for the list, a sentence for the project and
// the one thing to do next. No total means the first look is still running, 0 that the folder cannot be reached.
function stateOf(state){
  const {indexed,available,active,ready,failed,stopped,problem,done=0,total,missing}=state;
  const count=done+' of '+total,without=missing+(missing===1?' recording has':' recordings have')+' no transcript.';
  if(ready)return ['Ready','Transcripts are ready. '+(missing?without:'The recordings are sorted.'),'refresh','Show results'];
  if(indexed)return missing?[missing+' without transcript',without]:['Ready',''];
  const read=total>0&&done===total;
  if(active){
    if(total===undefined)return ['Starting…','The transcription is starting.','stopTranscribing','Stop'];
    if(!total)return ['Waiting for the folder','Waiting for the folder with the recordings. Is the drive connected?','stopTranscribing','Stop'];
    const left=timeLeft(state),{share}=audioDone(state),percent=share===undefined?'':'~'+Math.round(share*100)+'%';
    if(state.step?.name)return stepOf(state.step);
    if(done<total)return [['Transcribing '+count,percent,left].filter(Boolean).join(' · '),'Transcribing '+count+(percent&&' ('+percent+')')+(left&&', '+left)+'. Until then, the list is based on file names.','stopTranscribing','Stop'];
    return ['Sorting recordings…','Everything is transcribed. I’m sorting the recordings now.','stopTranscribing','Stop'];
  }
  const next=available?['transcribe',failed?'Try again':'Continue']:[];
  if(problem!==undefined)return ['Transcription not started',('The transcription could not start. '+problem).trim(),...next];
  if(failed&&read)return ['Stopped after the transcripts','Everything is transcribed, but a problem stopped the steps after it. Finished transcripts are kept.',...next];
  if(failed)return ['Transcription stopped','A problem stopped the transcription'+(total?' at '+count:'')+'. Finished transcripts are kept.',...next];
  if(done||stopped)return ['Stopped'+(total?' at '+count:''),'Stopped'+(total?' at '+count:'')+'. Finished transcripts are kept.',...next];
  return ['Not transcribed yet','Based on file names. '+(available?'Transcripts are next.':'No transcripts yet.')];
}
function showState(state){
  const [,text,action,label]=stateOf({...state,indexed:current.indexed});
  const basis=byId('basis'),button=byId('transcribe');
  basis.hidden=!text;
  if(basis.textContent!==text)basis.textContent=text;
  button.hidden=!action;
  button.textContent=label||'';
  button.onclick=()=>send(action);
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
    // The running step names the number of recordings itself.
    if(!p.temporary&&!(p.transcription?.active&&p.transcription.total))info.append(element('span',p.indexed&&p.episodes?count:p.tracks+(p.tracks===1?' recording':' recordings')));
    const [state]=stateOf({missing:p.missing,...p.transcription,indexed:p.indexed});
    const urgent=!p.indexed||p.missing;
    if(p.scanning)info.append(element('span','Scanning…','coral'));
    else if(p.failed)info.append(element('span','Check folders','coral'));
    else if(p.transcription)info.append(element('span',state,urgent?'coral':''));
    else if(p.checks)info.append(element('span',checks,'coral'));
    else info.append(element('span',state,urgent?'coral':''));
    const entry=element('div',undefined,'project-entry');
    const remove=element('button','×','remove-project');
    remove.setAttribute('aria-label','Remove '+p.title+' from list');
    remove.title='Remove from list. Files stay on disk.';
    remove.onclick=()=>send('remove:'+p.key);
    row.append(heading,info);
    if(p.scanning||p.transcription?.active){
      const state=p.scanning?{}:p.transcription.step?.name?p.transcription.step:p.transcription;
      const {done=0,total}=state,line=element('span',undefined,'progress'),bar=element('span');
      line.setAttribute('aria-hidden','true');
      const share=!total?total:state.name==='sorting'?undefined:done<total?(state.name&&!state.speed?done/total:audioDone(state).share??(done?done/total:undefined)):1;
      line.classList.toggle('open',share===undefined);
      if(share!==undefined)bar.style.transform='scaleX('+(total?Math.max(.01,share):0)+')';
      line.append(bar);
      row.append(line);
    }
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
byId('addProject').firstElementChild.onclick=()=>{toggleDrawer(false,false);byId('docs').focus({preventScroll:true})};
// Once there is a project, its list is the start page.
const hasProjects=()=>!!drawer.querySelector('.project-entry');
const driveEntry=byId('driveEntry'),driveLink=byId('driveLink');
let google;
// The line takes the helper's place while a Drive link is being entered.
function showGoogle(){
  const shown=!!google&&!driveEntry.hidden;
  byId('googleLine').hidden=!shown;
  byId('helper').hidden=shown;
  if(!shown)return;
  const [text,action]={
    off:['Private folder?','Connect Google'],
    waiting:['Continue in your browser.','Start again'],
    on:['Google is connected. I only see names.','Disconnect']
  }[google];
  byId('googleLine').querySelector('span').textContent=text;
  byId('google').textContent=action;
}
byId('google').onclick=()=>send(google==='on'?'googleOff':'google');
function editDrive(open){
  notice('');
  driveEntry.hidden=!open;
  showGoogle();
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
  const zoom={'+':1.5,'=':1.5,'-':1/1.5,'0':0}[e.key];
  if(!episode.hidden&&zoom!==undefined&&opened.track?.seconds&&!e.metaKey){
    e.preventDefault();
    if(zoom)zoomAt(zoom);
    else zoomTo(null);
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
  if(!start.hidden&&byId('photo').classList.contains('show')){if(!hasProjects())toggleDrawer(false)}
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
  if(event==='google'){google=payload;showGoogle()}
  if(event==='playback')receivePlayback(payload);
  if(event==='transcription'&&current)showState(payload);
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
  toggleDrawer(showProjects||hasProjects(),false);
}
byId('startHome').onclick=()=>toggleDrawer(hasProjects(),false);
for(const id of ['home','fileHome'])byId(id).onclick=()=>goHome(false);
for(const id of ['reset','fileReset'])byId(id).onclick=()=>goHome(true);
byId('fileTypes').onclick=()=>{closeEpisode();if(view!=='types')showPlot('types')};
for(const id of ['time','types'])byId(id).onclick=()=>{
  if(id!==view)showPlot(id);
  else if(id==='time'&&ranges.length){ranges=[];showTimeline()}
};
// The app keeps the choice and sets the class before the page shows.
const shades=document.querySelectorAll('.shade');
function showShade(){for(const button of shades)button.setAttribute('aria-pressed',root.classList.contains('night'))}
for(const button of shades)button.onclick=()=>{
  send(root.classList.toggle('night')?'night':'day');
  showShade();
};
showShade();
send('init');
