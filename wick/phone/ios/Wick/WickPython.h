#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// The trading program inside this app: the same Python as on a computer, see wick_companion/phone.py.
@interface WickPython : NSObject
/// Starts Python and the bots. Call it once, on a thread with enough stack.
+ (BOOL)startIn:(NSString *)folder host:(NSString *_Nonnull (^)(NSString *what, NSString *arg))host error:(NSError **)error;
+ (nullable NSData *)call:(NSString *)what arg:(NSString *)arg;
@end

NS_ASSUME_NONNULL_END
