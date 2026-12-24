import Foundation
import Security

/// The owner's platform keys in the iPhone's Keychain. They stay on this device and are readable after the first unlock, so that stops can be renewed while the phone is locked.
enum KeyBox {
    struct Failed: Error { let status: OSStatus }

    private static func item(_ name: String) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: "Wick", kSecAttrAccount: name]
    }

    static func get(_ name: String) -> Result<String?, Failed> {
        var out: CFTypeRef?
        let st = SecItemCopyMatching(item(name).merging([kSecReturnData: true]) { a, _ in a } as CFDictionary, &out)
        if st == errSecItemNotFound { return .success(nil) }
        guard st == errSecSuccess, let d = out as? Data else { return .failure(Failed(status: st)) }
        return .success(String(decoding: d, as: UTF8.self))
    }

    static func set(_ name: String, _ value: String) -> Bool {
        guard forget(name) else { return false }
        let more: [CFString: Any] = [kSecValueData: Data(value.utf8), kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        return SecItemAdd(item(name).merging(more) { a, _ in a } as CFDictionary, nil) == errSecSuccess
    }

    static func forget(_ name: String) -> Bool {
        let st = SecItemDelete(item(name) as CFDictionary)
        return st == errSecSuccess || st == errSecItemNotFound
    }
}
