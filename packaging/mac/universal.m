// One Finder entry for the native arm64 and x86_64 runtimes.
#import <Foundation/Foundation.h>
#include <unistd.h>
#include <stdio.h>
int main(int argc, char **argv) {
    @autoreleasepool {
#if defined(__arm64__)
        NSString *family = @"arm64";
#elif defined(__x86_64__)
        NSString *family = @"x86_64";
#else
#error Unsupported target
#endif
        NSString *relative = [NSString stringWithFormat:
            @"Contents/Helpers/TUSGPT-Decide-%@.app/Contents/MacOS/TUSGPT-Decide", family];
        NSString *path = [NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:relative];
        argv[0] = (char *)path.fileSystemRepresentation;
        if (!argv[0]) return 1;
        execv(argv[0], argv);
        perror("TUSGPT-Decide");
        return 1;
    }
}
