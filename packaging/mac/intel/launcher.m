// A private, relocatable CPython. Neither the UI nor its worker runs a shell.
#include <Python.h>
#import <Foundation/Foundation.h>

static void check(PyStatus status) {
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
}

static void addPath(PyConfig *config, NSString *path) {
    wchar_t *name = Py_DecodeLocale(path.fileSystemRepresentation, NULL);
    if (!name) Py_ExitStatusException(PyStatus_Error("Invalid resource path"));
    check(PyWideStringList_Append(&config->module_search_paths, name));
    PyMem_RawFree(name);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSBundle *bundle = NSBundle.mainBundle;
        NSString *home = [bundle.resourcePath stringByAppendingPathComponent:@"python"];
        NSString *stdlib = [home stringByAppendingPathComponent:@"lib/python3.12"];
        NSString *script = [bundle.resourcePath stringByAppendingPathComponent:@"start.py"];
        const char *program = bundle.executablePath.fileSystemRepresentation;
        unsetenv("__PYVENV_LAUNCHER__");
        unsetenv("PYTHONEXECUTABLE");

        PyPreConfig pre;
        PyPreConfig_InitIsolatedConfig(&pre);
        pre.utf8_mode = 1;
        check(Py_PreInitialize(&pre));

        PyConfig cfg;
        PyConfig_InitIsolatedConfig(&cfg);
        cfg.site_import = 0;
        cfg.write_bytecode = 0;
        cfg.buffered_stdio = 0;
        cfg.parse_argv = 0;
        cfg.module_search_paths_set = 1;
        check(PyConfig_SetBytesString(&cfg, &cfg.home, home.fileSystemRepresentation));
        check(PyConfig_SetBytesString(&cfg, &cfg.program_name, program));
        check(PyConfig_SetBytesString(&cfg, &cfg.executable, program));
        check(PyConfig_SetBytesString(&cfg, &cfg.run_filename, script.fileSystemRepresentation));
        addPath(&cfg, stdlib);
        addPath(&cfg, [stdlib stringByAppendingPathComponent:@"lib-dynload"]);
        // Keep option-looking arguments (such as --worker) for the application.
        check(PyConfig_SetBytesArgv(&cfg, argc, argv));
        PyStatus status = Py_InitializeFromConfig(&cfg);
        PyConfig_Clear(&cfg);
        check(status);
        return Py_RunMain();
    }
}
