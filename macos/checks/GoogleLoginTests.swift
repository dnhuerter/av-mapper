import Foundation

@main
struct GoogleLoginTests {
    static func main() {
        GoogleLogin.service="local.avmapper.check"
        defer { GoogleLogin.clear() }
        GoogleLogin.clear()
        precondition(!GoogleLogin.connected && GoogleLogin.token==nil)
        precondition(GoogleLogin.save("first") && GoogleLogin.save("second"))
        precondition(GoogleLogin.connected && GoogleLogin.token=="second")
        GoogleLogin.clear()
        precondition(!GoogleLogin.connected)
        print("Keychain OK")
    }
}
