import Foundation
import Security

/// The user's own Google sign-in. The refresh token lives in the login keychain and nowhere else.
enum GoogleLogin {
    static var service="local.avmapper.google"  // the check uses its own entry
    private static var item:[CFString:Any] { [kSecClass:kSecClassGenericPassword,kSecAttrService:service,kSecAttrAccount:"drive"] }
    static var token:String? {
        var found:CFTypeRef?
        guard SecItemCopyMatching(item.merging([kSecReturnData:true]){ $1 } as CFDictionary,&found)==errSecSuccess,
              let data=found as? Data else {return nil}
        return String(data:data,encoding:.utf8)
    }
    // Asks for attributes only, so macOS never prompts just to draw the button.
    static var connected:Bool { SecItemCopyMatching(item as CFDictionary,nil)==errSecSuccess }
    static func save(_ token:String)->Bool {
        clear()
        return SecItemAdd(item.merging([kSecValueData:Data(token.utf8)]){ $1 } as CFDictionary,nil)==errSecSuccess
    }
    static func clear(){ SecItemDelete(item as CFDictionary) }
}
