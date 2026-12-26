import AppKit
import AVFoundation
import UniformTypeIdentifiers
import WebKit

// Progress and the final snapshot are separate JSON lines, independent of pipe boundaries.
func readSnapshot(_ output:FileHandle, progress:([String:Any])->Void) -> [String:Any]? {
    var pendingLine = Data()
    var result: [String:Any]?
    while true {
        let chunk = output.availableData
        if chunk.isEmpty { return result }
        var start = chunk.startIndex
        while let end = chunk[start...].firstIndex(of:10) {
            pendingLine.append(chunk[start..<end])
            if let value = try? JSONSerialization.jsonObject(with:pendingLine) as? [String:Any] {
                if value["phase"] != nil { progress(value) }
                else { result = value }
            }
            pendingLine.removeAll(keepingCapacity:true)
            start = end+1
        }
        pendingLine.append(chunk[start...])
    }
}

final class Host: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    var window: NSWindow!
    var view: WKWebView!
    let prefs = UserDefaults.standard
    let projects = ProjectList()
    var locations = [String:String]()
    let snapshots=ProjectSnapshots()
    var jobs=[[String]:Process]()
    var foreground:[String]?
    var runningKeys=[[String]:String]()
    var updates=[[String]:[String:Any]]()
    var failures=Set<[String]>()
    var starting=Set<[String]>()
    var stalled=Set<[String]>()  // transcriptions that ended without a result
    var audioPaths=[String:String]()
    var player:(id:String,audio:AVAudioPlayer)?
    var partners=[String:AVAudioPlayer]()  // other tracks of the same recording, they follow the player
    var muted=Set<String>()
    var playerTimer:Timer?
    var signIn:Process?
    var transcriptions=[[String]:[String:Any]]()
    func cancel(_ paths:[String]){
        if let process=jobs.removeValue(forKey:paths),process.isRunning {process.terminate()}
        runningKeys[paths]=nil
        updates[paths]=nil
        if foreground==paths {foreground=nil}
    }
    var base: URL { Bundle.main.resourceURL! }
    func applicationDidFinishLaunching(_ notification: Notification) {
        prefs.register(defaults:["night":true])  // dark until someone chooses light
        let args = CommandLine.arguments
        if let n = args.firstIndex(of:"--connect"), n+1 < args.count {
            let path = URL(fileURLWithPath:args[n+1],isDirectory:true)
            if FileManager.default.fileExists(atPath:path.appendingPathComponent("archive_index.json").path) {
                projects.connect(path.path)
                if let data = try? Data(contentsOf: path.deletingLastPathComponent().appendingPathComponent("avmapper.local.json")),
                    let json = try? JSONSerialization.jsonObject(with:data) as? [String:Any],
                    let name = json["AVMAPPER_PROJECT_TITLE"] as? String {
                    prefs.set(name,forKey:"title")
                }
            }
        }
        let menu = NSMenu(), appItem = NSMenuItem(), main = NSMenu()
        menu.addItem(appItem); menu.setSubmenu(main,for:appItem)
        main.addItem(withTitle:"Hide takemap", action:#selector(NSApplication.hide(_:)), keyEquivalent:"h")
        main.addItem(withTitle:"Quit takemap", action:#selector(NSApplication.terminate(_:)), keyEquivalent:"q")
        let editItem = NSMenuItem(), edit = NSMenu(title:"Edit")
        menu.addItem(editItem)
        menu.setSubmenu(edit,for:editItem)
        edit.addItem(withTitle:"Cut",action:#selector(NSText.cut(_:)),keyEquivalent:"x")
        edit.addItem(withTitle:"Copy",action:#selector(NSText.copy(_:)),keyEquivalent:"c")
        edit.addItem(withTitle:"Paste",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        edit.addItem(withTitle:"Select All",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        NSApp.mainMenu = menu
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name:"av")
        if prefs.bool(forKey:"night") {
            config.userContentController.addUserScript(WKUserScript(source:"document.documentElement.classList.add('night')",
                                                                    injectionTime:.atDocumentStart,forMainFrameOnly:true))
        }
        view = WKWebView(frame:.zero,configuration:config)
        view.navigationDelegate = self
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width:1360,height:840)
        let size = NSSize(width:min(1230, screen.width-60),height:min(790,screen.height-62))
        window = NSWindow(contentRect:NSRect(origin:.zero,size:size), styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title="takemap"; window.titleVisibility = .hidden; window.titlebarAppearsTransparent = true
        backdrop(false)
        window.minSize=NSSize(width:710,height:590)
        window.contentView=view
        // WebKit's own gesture events get lost when a redraw replaces the element under the pointer.
        NSEvent.addLocalMonitorForEvents(matching:.magnify) { [weak self] event in
            guard let self, event.window==self.window else { return event }
            let point=self.view.convert(event.locationInWindow,from:nil)
            let y=self.view.isFlipped ? point.y : self.view.bounds.height-point.y
            self.view.callAsyncJavaScript("""
                document.elementFromPoint(x,y)?.dispatchEvent(new WheelEvent('wheel',
                  {ctrlKey:true,deltaY:-200*Math.log(Math.max(.1,1+by)),clientX:x,clientY:y,bubbles:true,cancelable:true}))
                """,arguments:["x":point.x,"y":y,"by":event.magnification],in:nil,in:.page,completionHandler:nil)
            return nil
        }
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        let web=base.appendingPathComponent("web")
        view.loadFileURL(web.appendingPathComponent("index.html"),allowingReadAccessTo:web)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool { true }
    func applicationWillTerminate(_ note:Notification) { for p in Array(jobs.values)+[signIn].compactMap({ $0 }) where p.isRunning {p.terminate()} }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void) {
        decisionHandler(action.request.url?.standardizedFileURL == base.appendingPathComponent("web/index.html").standardizedFileURL ? .allow : .cancel)
    }
    func emit(_ event:String,_ value:Any) {
        view.callAsyncJavaScript("window.accept(eventName, payload)", arguments:["eventName":event,"payload":value],
                                 in:nil, in:.page, completionHandler:nil)
    }
    var shown=(project:false,dark:false)
    func backdrop(_ project:Bool,dark:Bool=false){
        shown=(project,dark)
        if dark || prefs.bool(forKey:"night") {
            window.backgroundColor = NSColor(srgbRed:22/255,green:22/255,blue:20/255,alpha:1)
            window.appearance=NSAppearance(named:.darkAqua)
            return
        }
        window.backgroundColor = project ? NSColor(srgbRed:230/255,green:225/255,blue:211/255,alpha:1) : NSColor(srgbRed:243/255,green:240/255,blue:231/255,alpha:1)
        window.appearance=NSAppearance(named:.aqua)
    }
    var recent: [[String:Any]] { projects.entries }
    func remember(_ paths:[String], _ snapshot:[String:Any]){
        let rows=snapshot["rows"] as? [[String:Any]] ?? []
        let episodes=rows.filter{ !($0["code"] as? String ?? "").isEmpty }.count
        let checks=rows.filter{ ($0["status"] as? String ?? "").hasPrefix("Check ") }.count
        let previous=recent.first{ ($0["paths"] as? [String])==paths }
        let seconds=(snapshot["timeline"] as? [[String:Any]] ?? []).reduce(0){ $0+($1["seconds"] as? Int ?? 0) }
        let info:[String:Any]=["key":previous?["key"] as? String ?? UUID().uuidString,"paths":paths,
                              "title":snapshot["title"] as? String ?? "Project","stamp":snapshot["stamp"] as? String ?? "",
                              "episodes":episodes,"checks":checks,"tracks":snapshot["tracks"] as? Int ?? 0,"indexed":paths.count==1,"missing":previous?["missing"] as? Int ?? 0,"seconds":seconds]
        if let key=info["key"] as? String {
            do {try snapshots.save(snapshot,key:key)}
            catch {snapshots.discard(key)}
        }
        let kept=recent.filter{ ($0["paths"] as? [String]) != paths }
        let all=[info]+kept
        prefs.set(all,forKey:"recent")
        showProjects()
    }
    func showProjects(){
        var entries=recent
        for (paths,key) in runningKeys where !entries.contains(where:{ ($0["paths"] as? [String])==paths }) {
            let name=paths.first?.hasPrefix("drive:")==true ? "Drive project" : URL(fileURLWithPath:paths.last!).lastPathComponent
            entries.insert(["key":key,"paths":paths,"title":name,"temporary":true],at:0)
        }
        emit("projects",entries.map { item -> [String:Any] in
            var publicItem=item.filter { $0.key != "paths" }
            if let paths=item["paths"] as? [String] {
                publicItem["scanning"]=runningKeys[paths] != nil
                publicItem["failed"]=failures.contains(paths)
                if transcribing.contains(paths) || starting.contains(paths) || transcriptions[paths] != nil {publicItem["transcription"]=transcription(paths)}
            }
            return publicItem
        })
    }
    func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage){
        guard message.frameInfo.isMainFrame, let action=message.body as? String else{return}
        switch action {
        case "init":
            showProjects()
            showGoogle()
            checkTranscriptions()
            transcribeOpen()
            Timer.scheduledTimer(withTimeInterval:20,repeats:true){ [weak self] _ in self?.checkTranscriptions() }
            let args = CommandLine.arguments
            if args.contains("--projects") || (!recent.isEmpty && !args.contains("--welcome")) {
                emit("openProjects",true)
            }
            if args.contains("--connect"), let archive=projects.catalogArchive {
                run([archive],catalogOnly:true)
            }
        case let choice where choice.hasPrefix("remove:"):
            let key=String(choice.dropFirst(7))
            let paths=recent.first(where:{$0["key"] as? String==key})?["paths"] as? [String]
            if projects.remove(key) {
                if let paths=paths {cancel(paths); failures.remove(paths)}
                snapshots.discard(key)
                showProjects()
                emit("removed",true)
            }
        case "undoRemove":
            projects.undo()
            showProjects()
        case let choice where choice.hasPrefix("drive:"):
            guard choice.range(of:"^drive:[A-Za-z0-9_-]{10,256}$",options:.regularExpression) != nil else {
                emit("error","Use a Google Drive folder link.")
                return
            }
            locations["docs"]=choice
            emit("picked",["field":"docs","value":"Google Drive · …"+String(choice.suffix(6))])
        case "google":
            connectGoogle()
        case "googleOff":
            disconnectGoogle()
        case let choice where choice.hasPrefix("detail:"):
            let id=String(choice.dropFirst(7))
            guard id.range(of:"^[0-9a-f]{16}$",options:.regularExpression) != nil,
                  let paths=prefs.stringArray(forKey:"last") else{return}
            detail(id,paths)
        case let choice where choice.hasPrefix("play:"):
            let parts=choice.split(separator:":")
            guard parts.count>=3,let seconds=Double(parts[2]),seconds.isFinite else{return}
            var offsets=[String:Double]()
            for part in parts.dropFirst(3) {
                let pair=part.split(separator:"@")
                guard pair.count==2,let offset=Double(pair[1]),offset.isFinite else{return}
                offsets[String(pair[0])]=offset
            }
            play(String(parts[1]),from:seconds,with:offsets)
        case let choice where choice.hasPrefix("mute:"):
            muted=Set(choice.dropFirst(5).split(separator:",").map(String.init))
            applyMute()
        case let choice where choice.hasPrefix("aaf:"):
            let id=String(choice.dropFirst(4))
            guard id.range(of:"^[0-9a-f]{16}$",options:.regularExpression) != nil,
                  let paths=prefs.stringArray(forKey:"last"),paths.count==1 else{return}
            exportAAF(id,paths[0])
        case let choice where choice.hasPrefix("open:"):
            let id=String(choice.dropFirst(5))
            guard id.range(of:"^[A-Za-z0-9_-]{10,256}$",options:.regularExpression) != nil,
                  let url=URL(string:"https://drive.google.com/open?id="+id) else{return}
            NSWorkspace.shared.open(url)
        case "pause":
            pause()
        case "docs","audio":
            let panel=NSOpenPanel()
            panel.canChooseDirectories=true; panel.canChooseFiles=false
            panel.prompt="Choose folder"
            panel.message=action=="docs" ? "Where are your documents?" : "Where are your audio files?"
            panel.beginSheetModal(for:window) { res in
                guard res == .OK, let url=panel.url else{return}
                self.locations[action]=url.path
                self.emit("picked",["field":action,"value":url.lastPathComponent])
            }
        case let choice where choice.hasPrefix("project:"):
            let key=String(choice.dropFirst(8))
            if let paths=runningKeys.first(where:{$0.value==key})?.key {
                run(paths)
            } else if let paths=recent.first(where:{ ($0["key"] as? String)==key })?["paths"] as? [String] {
                if var saved=snapshots.load(key) {
                    saved["cached"]=true
                    prefs.set(paths,forKey:"last")
                    backdrop(true)
                    emit("data",saved)
                    showTranscription()
                    if snapshots.outdated(saved) {run(paths)}
                } else {run(paths)}
            }
        case "scan":
            if let first=locations["docs"] ?? locations["audio"] {
                run([locations["docs"] ?? first,locations["audio"] ?? first])
            }
            else { emit("folderNeeded",true) }
        case "transcribe":
            if let last=prefs.stringArray(forKey:"last"),canTranscribe(last) { transcribe(last) }
        case "stopTranscribing":
            if let last=prefs.stringArray(forKey:"last"),transcribing.contains(last) || starting.contains(last) { stopTranscribing(last) }
        case "ink":
            backdrop(true,dark:true)
        case "red":
            backdrop(true)
        case "night","day":
            prefs.set(action=="night",forKey:"night")
            backdrop(shown.project,dark:shown.dark)
        case "refresh":
            if let last=prefs.stringArray(forKey:"last"){ run(last) }
        case "cancel","reset","background":
            if action=="cancel",let paths=foreground {cancel(paths)}
            foreground=nil
            if action=="reset" { locations.removeAll(); backdrop(false) }
            else { emit("cancelled",true) }
            showProjects()
            if action=="background" {emit("openProjects",true)}
        default: break
        }
    }
    // Builds without a Google client keep the line hidden and read Drive through the connected archive.
    func showGoogle(){
        guard FileManager.default.fileExists(atPath:base.appendingPathComponent("google_client.json").path) else{return}
        emit("google",signIn != nil ? "waiting" : GoogleLogin.connected ? "on" : "off")
    }
    func google(_ arguments:[String],input:String?=nil,done:@escaping([String:Any]?)->Void) -> Process {
        let p=Process(), out=Pipe()
        p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        p.arguments=["-I","-B",base.appendingPathComponent("core/google_login.py").path]+arguments
        p.standardInput=pipe(input)
        p.standardOutput=out;p.standardError=FileHandle.nullDevice
        DispatchQueue.global(qos:.userInitiated).async {
            var result:[String:Any]?
            if (try? p.run()) != nil {
                result=readSnapshot(out.fileHandleForReading){ _ in }
                p.waitUntilExit()
            }
            DispatchQueue.main.async { done(result) }
        }
        return p
    }
    func pipe(_ text:String?) -> Any {
        guard let text=text else {return FileHandle.nullDevice}
        let input=Pipe()
        input.fileHandleForWriting.write(Data(text.utf8))
        input.fileHandleForWriting.closeFile()
        return input
    }
    func connectGoogle(){
        // A second click starts over, for example after the browser tab was closed.
        if let old=signIn,old.isRunning {old.terminate()}
        var p:Process!
        p=google([]) { result in
            guard self.signIn === p else{return}
            self.signIn=nil
            let token=result?["refresh_token"] as? String
            let saved=token.map(GoogleLogin.save) ?? false
            self.showGoogle()
            if saved {NSApp.activate(ignoringOtherApps:true)}
            else {self.emit("driveError",result?["error"] as? String ?? (token==nil ? "Google sign-in could not start." : "The keychain did not accept the sign-in."))}
        }
        signIn=p
        showGoogle()
    }
    func disconnectGoogle(){
        let token=GoogleLogin.token
        GoogleLogin.clear()
        showGoogle()
        _=google(["--revoke"],input:token ?? "") { result in
            if result?["revoked"]==nil {
                self.emit("driveError","Removed from this Mac. Google could not be reached, so also remove avmapper at myaccount.google.com/connections.")
            }
        }
    }
    // The work itself belongs to launchd (background.py next to the connected archive) and goes on without this app.
    var transcribing:[[String]] {
        get { prefs.array(forKey:"transcribing") as? [[String]] ?? [] }
        set { prefs.set(newValue,forKey:"transcribing") }
    }
    var stopped:[[String]] {  // by the user, so nothing starts these again by itself
        get { prefs.array(forKey:"stopped") as? [[String]] ?? [] }
        set { prefs.set(newValue,forKey:"stopped") }
    }
    func canTranscribe(_ paths:[String]) -> Bool {
        paths.count==2 && prefs.string(forKey:"archive") != nil
    }
    func background(_ flags:[String],_ paths:[String],done:@escaping(Bool,[String:Any]?,String)->Void) {
        guard let archive=prefs.string(forKey:"archive") else{return}
        let p=Process(), out=Pipe(), problem=Pipe()
        p.executableURL=URL(fileURLWithPath:"/Library/Frameworks/Python.framework/Versions/3.11/bin/python3")
        let script=URL(fileURLWithPath:archive).deletingLastPathComponent().appendingPathComponent("background.py").path
        p.arguments=["-E","-B",script]+flags+[paths[1],paths[0]]  // the app keeps documents first
        p.standardOutput=out;p.standardError=problem
        DispatchQueue.global(qos:.utility).async {
            var result:[String:Any]?, text="Python 3.11 is missing."
            if (try? p.run()) != nil {
                result=readSnapshot(out.fileHandleForReading){ _ in }
                text=String(decoding:problem.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
                p.waitUntilExit()
            }
            DispatchQueue.main.async { done(p.processIdentifier != 0 && p.terminationStatus==0,result,text) }
        }
    }
    // The view never gets a path, so only these values pass.
    func transcription(_ paths:[String]) -> [String:Any] {
        var state=(transcriptions[paths] ?? [:]).filter { ["done","total","ready","problem","heard","speed","since","seconds"].contains($0.key) }
        state["available"]=canTranscribe(paths)
        state["active"]=transcribing.contains(paths) || starting.contains(paths)
        state["failed"]=stalled.contains(paths)
        state["stopped"]=stopped.contains(paths)
        let entry=recent.first{ ($0["paths"] as? [String])==paths }
        state["missing"]=entry?["missing"]
        if state["seconds"] as? Double ?? 0 == 0 {state["seconds"]=entry?["seconds"]}  // the run also reads files that the list leaves out
        return state
    }
    func transcribe(_ paths:[String]){
        guard starting.insert(paths).inserted else{return}
        stopped.removeAll{ $0==paths }
        showProjects()  // says "Starting…" at once, a big Drive folder needs some seconds
        showTranscription()
        background([],paths) { started,_,text in
            self.starting.remove(paths)
            guard started else{
                self.stalled.insert(paths)
                self.transcriptions[paths]=["problem":text.split(separator:"\n").last.map(String.init) ?? ""]
                self.showProjects()
                self.showTranscription()
                return
            }
            self.stalled.remove(paths)
            if self.stopped.contains(paths) {self.stopTranscribing(paths);return}  // Stop was pressed meanwhile
            if !self.transcribing.contains(paths) {self.transcribing.append(paths)}
            self.checkTranscriptions()
        }
    }
    // Every project without transcripts starts by itself. One that was stopped or failed waits for the user.
    func transcribeOpen(){
        for item in recent {
            guard let paths=item["paths"] as? [String],item["tracks"] as? Int ?? 0 > 0,canTranscribe(paths),
                  !transcribing.contains(paths),!stopped.contains(paths),!stalled.contains(paths) else{continue}
            transcribe(paths)
        }
    }
    func stopTranscribing(_ paths:[String]){
        if !stopped.contains(paths) {stopped.append(paths)}
        transcribing.removeAll{ $0==paths }
        background(["--stop"],paths) { _,_,_ in }
        showProjects()
        showTranscription()
    }
    func checkTranscriptions(){
        for paths in transcribing {
            background(["--status"],paths) { ok,state,_ in
                guard ok,let state=state,self.transcribing.contains(paths) else{return}
                self.transcriptions[paths]=state
                if state["active"] as? Bool != true {
                    self.transcribing.removeAll{ $0==paths }
                    if state["indexed"] as? Bool==true,let cache=state["cache"] as? String {self.finished(paths,[cache],state)}
                    else {self.stalled.insert(paths)}
                }
                self.showProjects()
                self.showTranscription()
            }
        }
    }
    // The folder preview turns into the indexed project under the same title.
    func finished(_ paths:[String],_ index:[String],_ state:[String:Any]){
        let missing=max(0,(state["total"] as? Int ?? 0)-(state["done"] as? Int ?? 0))
        transcriptions[index]=["ready":true]  // until the open preview is replaced by the result
        prefs.set(recent.filter{ ($0["paths"] as? [String]) != index }.map { item -> [String:Any] in
            guard item["paths"] as? [String]==paths else{return item}
            if let key=item["key"] as? String {snapshots.discard(key)}
            return item.merging(["paths":index,"indexed":true,"missing":missing]){ $1 }
        },forKey:"recent")
        if prefs.stringArray(forKey:"last")==paths {prefs.set(index,forKey:"last")}
    }
    func showTranscription(){
        guard let last=prefs.stringArray(forKey:"last") else{return}
        emit("transcription",transcription(last))
        guard canTranscribe(last),!transcribing.contains(last),transcriptions[last]==nil else{return}
        background(["--status"],last) { ok,state,_ in  // stopped before the app was opened
            guard ok,let state=state,!self.transcribing.contains(last) else{return}
            self.transcriptions[last]=state
            if self.prefs.stringArray(forKey:"last")==last {self.emit("transcription",self.transcription(last))}
        }
    }
    // Waveform, facts and transcript of one recording. Read on request and never saved.
    func detail(_ id:String,_ paths:[String]){
        let p=Process(), out=Pipe()
        p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        p.arguments=["-I","-B",base.appendingPathComponent("core/recording.py").path,id]+paths
        p.standardOutput=out;p.standardError=FileHandle.nullDevice
        DispatchQueue.global(qos:.userInitiated).async {
            var result:[String:Any]?
            if (try? p.run()) != nil {
                result=readSnapshot(out.fileHandleForReading){ _ in }
                p.waitUntilExit()
            }
            DispatchQueue.main.async {
                if let path=result?.removeValue(forKey:"path") as? String {
                    self.audioPaths[id]=path
                    result?["playable"]=true
                }
                self.emit("detail",result ?? ["id":id,"error":"Details could not be read. Refresh the project."])
            }
        }
    }
    func exportAAF(_ id:String,_ cache:String){
        let panel=NSSavePanel()
        panel.allowedContentTypes=[UTType(filenameExtension:"aaf") ?? .data]
        panel.nameFieldStringValue=URL(fileURLWithPath:audioPaths[id] ?? "Session").deletingPathExtension().lastPathComponent+".aaf"
        panel.message="Save all tracks of this recording in sync"
        panel.beginSheetModal(for:window) { answer in
            guard answer == .OK,let target=panel.url else{return}
            self.emit("aaf",["busy":true])
            let p=Process(), out=Pipe()
            // pyaaf2 is installed next to the nightly run's packages.
            p.executableURL=URL(fileURLWithPath:"/Library/Frameworks/Python.framework/Versions/3.11/bin/python3")
            p.arguments=["-E","-B",self.base.appendingPathComponent("core/recording.py").path,"--aaf",target.path,id,cache]
            p.standardOutput=out;p.standardError=FileHandle.nullDevice
            DispatchQueue.global(qos:.userInitiated).async {
                var result:[String:Any]?
                if (try? p.run()) != nil {
                    result=readSnapshot(out.fileHandleForReading){ _ in }
                    p.waitUntilExit()
                }
                DispatchQueue.main.async { self.emit("aaf",result ?? ["error":"The AAF could not be written."]) }
            }
        }
    }
    // Native playback, so the web view needs neither the path nor access to the audio folders.
    // Partner tracks start on the same device clock, so they stay together to the sample. That needs stop() and a new
    // prepareToPlay() at each position: after pause() old buffers shift the tracks by some milliseconds.
    // shortcut: clock drift between devices is not corrected, resample when long takes of two recorders run apart
    func play(_ id:String,from seconds:Double,with offsets:[String:Double]){
        if player?.id != id {
            pause()
            player=nil
            if let audio=load(id) { player=(id,audio) }
        }
        partners.values.forEach { $0.stop() }
        partners=partners.filter { offsets[$0.key] != nil }
        for id in offsets.keys where partners[id]==nil { partners[id]=load(id) }
        guard let audio=player?.audio else {
            emit("playback",["id":id,"playing":false,"error":"This recording cannot be played."])
            return
        }
        applyMute()
        audio.stop()
        audio.currentTime=min(max(0,seconds),audio.duration)
        audio.prepareToPlay()
        for (id,partner) in partners {
            partner.currentTime=min(max(0,audio.currentTime-(offsets[id] ?? 0)),partner.duration)
            partner.prepareToPlay()
        }
        let position=audio.currentTime, start=audio.deviceCurrentTime+(partners.isEmpty ? 0 : 0.15)
        guard partners.isEmpty ? audio.play() : audio.play(atTime:start) else {
            emit("playback",["id":id,"playing":false,"error":"This recording cannot be played."])
            return
        }
        for (id,partner) in partners {
            let own=position-(offsets[id] ?? 0)
            guard own<partner.duration else{continue}
            partner.play(atTime:start+max(0,-own))
        }
        playerTimer?.invalidate()
        playerTimer=Timer.scheduledTimer(withTimeInterval:0.1,repeats:true){ [weak self] _ in self?.reportPlayback() }
        reportPlayback()
    }
    func load(_ id:String)->AVAudioPlayer? {
        audioPaths[id].flatMap { try? AVAudioPlayer(contentsOf:URL(fileURLWithPath:$0)) }
    }
    func applyMute(){
        if let current=player { current.audio.volume=muted.contains(current.id) ? 0 : 1 }
        for (id,partner) in partners { partner.volume=muted.contains(id) ? 0 : 1 }
    }
    func reportPlayback(){
        guard let current=player else{return}
        if !current.audio.isPlaying {
            playerTimer?.invalidate()
            partners.values.forEach { $0.pause() }
        }
        emit("playback",["id":current.id,"playing":current.audio.isPlaying,"time":current.audio.currentTime])
    }
    func pause(){
        guard let audio=player?.audio,audio.isPlaying else{return}
        audio.pause()
        reportPlayback()
    }
    func run(_ paths:[String], catalogOnly:Bool=false){
        guard paths.count==1 || paths.count==2 else{return}
        if !catalogOnly {
            foreground=paths
            emit("busy",true)
            if let update=updates[paths] { emit("progress",update) }
        }
        if jobs[paths] != nil {return}
        failures.remove(paths)
        let p=Process(), out=Pipe()
        jobs[paths]=p
        if !catalogOnly {
            runningKeys[paths]=recent.first(where:{($0["paths"] as? [String])==paths})?["key"] as? String ?? UUID().uuidString
        }
        let drive = paths.first?.hasPrefix("drive:") == true
        let google = drive ? GoogleLogin.token : nil
        let python = drive && google==nil ? "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3" : "/usr/bin/python3"
        if let google=google {p.standardInput=pipe(google)}
        else if drive, let archive = prefs.string(forKey:"archive") {
            var env = ProcessInfo.processInfo.environment
            env["AVMAPPER_PREVIEW_ROOT"] = URL(fileURLWithPath:archive).deletingLastPathComponent().path
            p.environment = env
        }
        p.executableURL=URL(fileURLWithPath:python)
        p.arguments=[drive && google==nil ? "-E" : "-I","-B",base.appendingPathComponent("core/snapshot.py").path]+(catalogOnly ? [] : ["--progress"])+(google==nil ? [] : ["--google"])+paths
        p.standardOutput=out;p.standardError=FileHandle.nullDevice
        DispatchQueue.global(qos:.userInitiated).async {
            let result:[String:Any]?
            do {
                try p.run()
                DispatchQueue.main.async {
                    if self.jobs[paths] !== p && p.isRunning { p.terminate() }
                }
                result=readSnapshot(out.fileHandleForReading) { update in
                    DispatchQueue.main.async {
                        guard self.jobs[paths] === p else{return}
                        self.updates[paths]=update
                        if self.foreground==paths {self.emit("progress",update)}
                    }
                }
                p.waitUntilExit()
            } catch { result=nil }
            DispatchQueue.main.async {
                guard self.jobs[paths] === p else{return}
                let active=self.foreground==paths
                self.cancel(paths)
                guard var snapshot=result,snapshot["rows"] != nil else{
                    self.failures.insert(paths)
                    self.showProjects()
                    if result?["signedOut"] != nil {
                        GoogleLogin.clear()
                        self.showGoogle()
                    }
                    guard active else{return}
                    self.emit(drive ? "driveError" : "error",result?["error"] as? String ?? "Project unavailable. Check your folders.")
                    return
                }
                if paths.count==1 {
                    let own=self.recent.first{ ($0["paths"] as? [String])==paths }?["title"] as? String
                    if let title=paths.first==self.prefs.string(forKey:"archive") ? self.prefs.string(forKey:"title") : own {snapshot["title"]=title}
                }
                // A background catalog refresh can finish after the entry was removed.
                if catalogOnly && self.projects.catalogArchive != paths.first { return }
                self.remember(paths,snapshot)
                self.transcribeOpen()
                guard active else{return}
                self.prefs.set(paths,forKey:"last")
                if paths.count==1 {self.transcriptions[paths]=nil}
                self.backdrop(true)
                self.emit("data",snapshot)
                self.showTranscription()
            }
        }
    }
}
let app=NSApplication.shared
let host=Host()
app.setActivationPolicy(.regular)
app.delegate=host
app.run()
