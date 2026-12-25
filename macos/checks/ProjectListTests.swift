import Foundation

@main
struct ProjectListTests {
    static func main() {
        let suite = "avmapper.tests." + UUID().uuidString
        let prefs = UserDefaults(suiteName:suite)!
        defer { prefs.removePersistentDomain(forName:suite) }
        let projects = ProjectList(prefs)
        let archive = "/example/archive"
        let other = ["/example/scripts", "/example/audio"]
        projects.connect(archive)
        prefs.set([["key":"a","title":"Same","paths":[archive]],
                   ["key":"b","title":"Same","paths":other]],forKey:"recent")
        prefs.set([archive],forKey:"last")
        precondition(!projects.remove("missing"))
        precondition(projects.remove("a"))
        let reopened = ProjectList(prefs)
        precondition(reopened.catalogArchive == nil && prefs.stringArray(forKey:"last") == nil)
        precondition(reopened.entries.count == 1 && reopened.entries[0]["key"] as? String == "b")
        precondition(prefs.string(forKey:"archive") == archive)
        projects.undo()
        projects.undo()
        precondition(projects.entries.count == 2 && projects.entries[0]["key"] as? String == "a")
        precondition(projects.catalogArchive == archive && prefs.stringArray(forKey:"last") == [archive])
        precondition(projects.remove("b") && prefs.stringArray(forKey:"last") == [archive])
        precondition(projects.remove("a") && projects.entries.isEmpty)
        projects.connect(archive)
        precondition(projects.catalogArchive == archive)
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(suite)
        defer { try? FileManager.default.removeItem(at:dir) }
        let cache=ProjectSnapshots(build:"1",directory:dir)
        let key=UUID().uuidString
        try! cache.save(["rows":[],"timeline":[],"types":[],"title":"Preview"],key:key)
        precondition(cache.load(key)?["title"] as? String=="Preview")
        precondition(!cache.outdated(cache.load(key)!) && ProjectSnapshots(build:"2",directory:dir).outdated(cache.load(key)!))
        precondition(cache.outdated(["title":"Saved before builds were stored"]))
        precondition(cache.load(UUID().uuidString)==nil)
        cache.discard(key)
        precondition(cache.load(key)==nil)
        print("Isolated preferences and snapshot checks passed")
    }
}
