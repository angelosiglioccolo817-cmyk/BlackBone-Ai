// Aggancia la finestra di un emulatore nativo dentro la finestra di BlackBone (solo Windows, via user32).
const koffi = require("koffi");
const u = koffi.load("user32.dll");
const RECT = koffi.struct("RECT", { l: "int32", t: "int32", r: "int32", b: "int32" });
const Proc = koffi.proto("bool __stdcall EnumProc(uint64_t hwnd, intptr_t lp)");
const EnumWindows = u.func("bool __stdcall EnumWindows(EnumProc *cb, intptr_t lp)");
const GetPid = u.func("uint32_t __stdcall GetWindowThreadProcessId(uint64_t hwnd, _Out_ uint32_t *pid)");
const IsVisible = u.func("bool __stdcall IsWindowVisible(uint64_t hwnd)");
const GetRect = u.func("bool __stdcall GetWindowRect(uint64_t hwnd, _Out_ RECT *r)");
const SetParent = u.func("uint64_t __stdcall SetParent(uint64_t child, uint64_t parent)");
const GetLong = u.func("intptr_t __stdcall GetWindowLongPtrW(uint64_t hwnd, int idx)");
const SetLong = u.func("intptr_t __stdcall SetWindowLongPtrW(uint64_t hwnd, int idx, intptr_t v)");
const SetPos = u.func("bool __stdcall SetWindowPos(uint64_t hwnd, uint64_t after, int x, int y, int w, int h, uint32_t flags)");
const Close = u.func("bool __stdcall PostMessageW(uint64_t hwnd, uint32_t msg, uint64_t w, intptr_t l)");

// finestra visibile più grande di un processo (null se non c'è ancora)
exports.find = pid => {
  let best = null, area = 0;
  EnumWindows((h, lp) => {
    const o = [0]; GetPid(h, o);
    if (o[0] === pid && IsVisible(h)) {
      const r = {}; GetRect(h, r);
      const a = (r.r - r.l) * (r.b - r.t);
      if (a > 200 * 150 && a > area) { area = a; best = BigInt(h); }
    }
    return true;
  });
  return best;
};
exports.attach = (child, parent, r) => {
  SetParent(child, parent);
  let st = BigInt.asUintN(32, BigInt(GetLong(child, -16)));
  st &= ~BigInt(0x80000000 | 0x00C00000 | 0x00040000 | 0x00080000 | 0x00020000 | 0x00010000);
  st |= BigInt(0x40000000 | 0x10000000);
  SetLong(child, -16, BigInt.asIntN(64, st));
  exports.move(child, r, 0x0020);
};
exports.move = (child, r, extra = 0) => SetPos(child, 0, r.x, r.y, r.w, r.h, 0x0040 | extra);
exports.close = h => Close(h, 0x0010, 0, 0);
