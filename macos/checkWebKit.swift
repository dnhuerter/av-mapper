import AppKit
import WebKit
let app = NSApplication.shared
let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1]).standardizedFileURL
let data = try! JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile())
final class Checker: NSObject,WKNavigationDelegate {
    let win = NSWindow(contentRect: NSRect(x:0,y:0,width:1230,height:766),styleMask:.borderless,backing:.buffered,defer:false)
    let web = WKWebView(frame:NSRect(x:0,y:0,width:1230,height:766))
    func run(){
        win.contentView=web
        web.navigationDelegate=self
        web.loadFileURL(url,allowingReadAccessTo:url.deletingLastPathComponent())
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        web.callAsyncJavaScript("""
        const wait = ms=>new Promise(r=>setTimeout(r,ms));
        const get=s=>document.querySelector(s);
        window.accept('projects',[{key:'test',title:'Example',episodes:7,checks:2,tracks:8,stamp:payload.stamp,indexed:true}]);
        await document.fonts.ready;
        document.getAnimations().forEach(a=>a.finish());
        const target=document.elementFromPoint(innerWidth*.8,innerHeight*.32);
        if(!target.closest('#archive'))throw Error('SD click '+target.tagName);
        target.click();
        await document.fonts.ready;
        await wait(350);
        document.getAnimations().forEach(a=>a.finish());
        const delta=(a,b)=>Math.abs(get(a).getBoundingClientRect().top-get(b).getBoundingClientRect().top);
        const report=()=>['#start','.left','#photo','#drawer','.intro','#drawer h2','.chooser','#projects','.intro i','#drawer h2 i'].map(s=>[s,get(s).getBoundingClientRect().y,get(s).getBoundingClientRect().height,getComputedStyle(get(s)).transform].join(' ')).join(' / ');
        if(delta('.intro','#drawer h2')>1||delta('.chooser','#projects')>1||delta('.intro i','#drawer h2 i')>1)throw Error(report());
        const panel=get('#drawer');
        const left=get('.intro').getBoundingClientRect().top;
        panel.scrollTop=panel.scrollHeight;
        if(get('#drawer h2').getBoundingClientRect().bottom>1)throw Error('short list title');
        panel.scrollTop=0;
        window.accept('projects',Array.from({length:10},(_,i)=>({key:String(i),title:'Example '+i,episodes:7,checks:2,tracks:8,stamp:payload.stamp,indexed:true})));
        panel.scrollTop=get('.project-entry').getBoundingClientRect().height-14;
        await wait(350);
        if(delta('.project-entry:nth-child(2)','.chooser')>1)throw Error('project snap '+panel.scrollTop+' '+report());
        window.accept('removed',true);
        if(get('#projectUndo').hidden||get('#projectUndo').getBoundingClientRect().right>innerWidth/2)throw Error('undo position');
        get('#undoRemove').click();
        if(!get('#projectUndo').hidden)throw Error('undo still visible');
        panel.scrollTop=panel.scrollHeight;
        if(get('#drawer h2').getBoundingClientRect().bottom>0||get('.project-entry:last-child').getBoundingClientRect().bottom>innerHeight+1||get('.intro').getBoundingClientRect().top!==left)throw Error('scroll');
        window.accept('busy',true);
        window.accept('progress',{phase:'audio',done:8,total:24,elapsed:15,scripts:true});
        await wait(250);
        if(get('#checking').hidden||getComputedStyle(panel).visibility!=='hidden')throw Error('project scan visibility');
        if(!get('#checkCount').textContent.includes('30 s left')||get('#checkLine').getAttribute('aria-valuenow')!=='8')throw Error('scan estimate');
        window.accept('progress',{phase:'overview',done:50,total:100});
        if(get('#checkCount').textContent!=='50% · Building timeline'||get('#checkLine span').style.transform!=='scaleX(0.5)')throw Error('overview progress');
        window.accept('data',payload);
        if(!get('#checking').hidden)throw Error('scan completion');
        await wait(320);
        const center=get('.latest').getBoundingClientRect();
        if(Math.abs(center.x+center.width/2-innerWidth/2)>2)throw Error('latest '+center.x);
        const items=document.querySelectorAll('.moment');
        if(items.length!==payload.tracks)throw Error('tracks');
        const ordered=[...payload.timeline].sort((a,b)=>(a.date||'z').localeCompare(b.date||'z'));
        for(let i=0;i<items.length;i++){
          items[i].click();
          document.getAnimations().forEach(a=>a.finish());
          if(!get('#files [aria-current]').textContent.includes(ordered[i].name))throw Error('current file');
          if(!get('#listing').inert||get('#episodeTitle').textContent!==payload.rows[ordered[i].row].name)throw Error('detail');
        }
        const facts=get('#facts').getBoundingClientRect(),stage=get('#stage').getBoundingClientRect(),text=get('#transcript').getBoundingClientRect();
        if(innerWidth>1000&&(facts.right>stage.left||stage.right>text.left))throw Error('three columns');
        const swipe=deltaX=>get('#story').dispatchEvent(new WheelEvent('wheel',{deltaX,bubbles:true,cancelable:true}));
        const previous=ordered.at(-2);
        swipe(64);
        swipe(68);
        if(get('#episodeTitle').textContent!==payload.rows[previous.row].name)throw Error('swipe');
        if(getComputedStyle(get('#files [aria-current] b')).color!=='rgb(190, 38, 22)')throw Error('recording color');
        await wait(200);
        swipe(-75);
        if(get('#episodeTitle').textContent!==payload.rows[ordered.at(-1).row].name)throw Error('swipe back');
        get('#all').click();
        const heads=document.querySelectorAll('.episode-row');
        heads[4].click();
        document.getAnimations().forEach(a=>a.finish());
        if(!get('#listing').inert||get('#episodeTitle').textContent!==payload.rows[4].name)throw Error('full sheet');
        await wait(200);
        swipe(75);
        const first=ordered.find(t=>t.row===4);
        if(!get('#files [aria-current]').textContent.includes(first.name))throw Error('first take');
        get('#all').click();
        get('#types').click();
        if(!get('#board').classList.contains('dark')||get('#listing').hidden)throw Error('mode');
        get('#home').click();
        await wait(220);
        if(get('#start').hidden||get('#photo').classList.contains('show'))throw Error('home');
        return 'Passed WebKit';
        """, arguments:["payload":data],in:nil,in:.page){ result in
            switch result{
            case .success(let value):print(value);exit(0)
            case .failure(let e):print(e as NSError);exit(1)
            }
        }
    }
}
let checker=Checker()
checker.run()
DispatchQueue.main.asyncAfter(deadline:.now()+12){print("WebKit timeout");exit(1)}
app.run()
