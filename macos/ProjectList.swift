import Foundation

/// Only list preferences belong here. Removing a reference never touches the project on disk.
final class ProjectList {
    private let prefs: UserDefaults
    private var removed: (entry: [String:Any], index: Int, wasLast: Bool)?

    init(_ prefs: UserDefaults = .standard) { self.prefs = prefs }

    var entries: [[String:Any]] { prefs.array(forKey:"recent") as? [[String:Any]] ?? [] }
    var catalogArchive: String? {
        prefs.bool(forKey:"hideArchive") ? nil : prefs.string(forKey:"archive")
    }

    func connect(_ path: String) {
        prefs.set(path,forKey:"archive")
        prefs.removeObject(forKey:"hideArchive")
    }

    func remove(_ key: String) -> Bool {
        var list = entries
        guard let index = list.firstIndex(where:{ $0["key"] as? String == key }),
              let paths = list[index]["paths"] as? [String] else { return false }
        let wasLast = paths == prefs.stringArray(forKey:"last")
        removed = (list.remove(at:index),index,wasLast)
        prefs.set(list,forKey:"recent")
        if wasLast { prefs.removeObject(forKey:"last") }
        if paths.count == 1, paths.first == prefs.string(forKey:"archive") {
            prefs.set(true,forKey:"hideArchive")
        }
        return true
    }

    func undo() {
        guard let saved = removed, let paths = saved.entry["paths"] as? [String] else { return }
        removed = nil
        var list = entries
        guard !list.contains(where:{ $0["paths"] as? [String] == paths }) else { return }
        list.insert(saved.entry,at:min(saved.index,list.count))
        prefs.set(list,forKey:"recent")
        if saved.wasLast && prefs.stringArray(forKey:"last") == nil {
            prefs.set(paths,forKey:"last")
        }
        if paths.count == 1, paths.first == prefs.string(forKey:"archive") {
            prefs.removeObject(forKey:"hideArchive")
        }
    }
}

/// Private local summaries only. No raw audio, source paths or transcripts.
struct ProjectSnapshots {
    let directory: URL
    init(directory: URL = FileManager.default.urls(for:.cachesDirectory,in:.userDomainMask)[0]
        .appendingPathComponent("local.avmapper.projectview/summaries-v1",isDirectory:true)) {
        self.directory=directory
    }
    private func url(_ key:String) -> URL? {
        guard let id=UUID(uuidString:key) else {return nil}
        return directory.appendingPathComponent(id.uuidString+".json")
    }
    func save(_ snapshot:[String:Any], key:String) throws {
        guard let file=url(key) else {return}
        try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        try JSONSerialization.data(withJSONObject:snapshot).write(to:file,options:.atomic)
    }
    func load(_ key:String) -> [String:Any]? {
        guard let file=url(key),let data=try? Data(contentsOf:file),
              let value=try? JSONSerialization.jsonObject(with:data) as? [String:Any],
              value["rows"] is [[String:Any]],value["timeline"] is [[String:Any]],
              value["types"] is [[String:Any]] else{return nil}
        return value
    }
    func discard(_ key:String){
        if let file=url(key){try? FileManager.default.removeItem(at:file)}
    }
}
