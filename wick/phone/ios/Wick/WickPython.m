#import "WickPython.h"
#import <Python/Python.h>

static NSString *(^theHost)(NSString *, NSString *);
static PyObject *phone;

static PyObject *host(PyObject *self, PyObject *args) {
    const char *what, *arg;
    if (!PyArg_ParseTuple(args, "ss", &what, &arg)) return NULL;
    PyObject *out;
    @autoreleasepool {
        NSString *w = @(what), *a = @(arg), *said;
        Py_BEGIN_ALLOW_THREADS
        said = theHost(w, a);
        Py_END_ALLOW_THREADS
        out = PyUnicode_FromString(said.UTF8String ?: "{}");
    }
    return out;
}
static PyMethodDef hostDef = {"host", host, METH_VARARGS, "What only the phone can do"};

@implementation WickPython

+ (NSError *)failure:(NSString *)what {
    PyObject *e = PyErr_GetRaisedException();
    if (e) {
        PyObject *text = PyObject_Repr(e);
        const char *t = text ? PyUnicode_AsUTF8(text) : NULL;
        if (t) what = [NSString stringWithFormat:@"%@: %s", what, t];
        PyErr_Clear();
        Py_XDECREF(text);
        PyErr_DisplayException(e);                  // the whole story goes to the system's log
        Py_DECREF(e);
    }
    return [NSError errorWithDomain:@"Wick" code:1 userInfo:@{NSLocalizedDescriptionKey: what}];
}

+ (PyStatus)set:(wchar_t **)place of:(PyConfig *)config to:(NSString *)text {
    return PyConfig_SetBytesString(config, place, text.UTF8String);
}

+ (BOOL)startIn:(NSString *)folder host:(NSString *(^)(NSString *, NSString *))hostBlock error:(NSError **)error {
    theHost = [hostBlock copy];
    NSString *bundle = NSBundle.mainBundle.resourcePath;
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    PyStatus st = Py_PreInitialize(&pre);
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.use_system_logger = 1;
    config.buffered_stdio = 0;
    config.write_bytecode = 0;                      // the app's own folder can't be written
    config.install_signal_handlers = 0;
    if (!PyStatus_Exception(st)) st = [self set:&config.home of:&config to:[bundle stringByAppendingPathComponent:@"python"]];
    if (!PyStatus_Exception(st)) st = PyConfig_Read(&config);
    if (!PyStatus_Exception(st)) st = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(st)) {
        if (error) *error = [NSError errorWithDomain:@"Wick" code:1 userInfo:@{NSLocalizedDescriptionKey: @(st.err_msg ?: "Python did not start")}];
        return NO;
    }
    // Only now: Py_InitializeFromConfig works out the search path itself and would drop folders that were added before
    PyObject *path = PySys_GetObject("path");       // borrowed
    for (NSString *part in @[@"app", @"app_packages"]) {
        PyObject *f = PyUnicode_FromString([bundle stringByAppendingPathComponent:part].UTF8String);
        if (path && f) PyList_Append(path, f);
        Py_XDECREF(f);
    }
    phone = PyImport_ImportModule("wick_companion.phone");
    PyObject *h = phone ? PyCFunction_New(&hostDef, NULL) : NULL;
    PyObject *r = h ? PyObject_CallMethod(phone, "start", "ssO", folder.UTF8String, "ios", h) : NULL;
    if (!r && error) *error = [self failure:@"Wick's program did not start"];
    BOOL good = r != NULL;
    Py_XDECREF(r);
    Py_XDECREF(h);
    PyEval_SaveThread();                            // from here on every call takes the lock for itself
    return good;
}

+ (NSData *)call:(NSString *)what arg:(NSString *)arg {
    PyGILState_STATE g = PyGILState_Ensure();
    NSData *out = nil;
    PyObject *r = PyObject_CallMethod(phone, "call", "ss", what.UTF8String, arg.UTF8String);
    char *bytes;
    Py_ssize_t n;
    if (r && PyBytes_AsStringAndSize(r, &bytes, &n) == 0) out = [NSData dataWithBytes:bytes length:(NSUInteger)n];
    if (PyErr_Occurred()) PyErr_Print();
    Py_XDECREF(r);
    PyGILState_Release(g);
    return out;
}
@end
