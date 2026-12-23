"""Sculpting kit: distance fields for organic shapes, meshes for everything else.

A *field* is a function f(P) -> distance in mm for an (N, 3) array of points,
negative inside. Fields blend softly, take scales, folds and panel lines, and
become a closed mesh with ``carve``. Hard edged armour is built directly from
bevelled convex blocks (``block``). Both end up as manifold3d solids, so the
exact display, dial and screw openings are cut the same way everywhere.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import manifold3d as md
import numpy as np
from scipy.spatial import ConvexHull, HalfspaceIntersection
from skimage.measure import marching_cubes

QUALITY = dict(h=0.35, tol=0.010)       # build.py sets a coarser grid for drafts
F = np.float32


def A(*v):
    return np.array(v, dtype=F)


# ---------------------------------------------------------------- blending
def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def U(*fs, k=0.0):
    """Union, softly blended over k millimetres."""
    def f(P):
        d = fs[0](P)
        for g in fs[1:]:
            d = smin(d, g(P), k)
        return d
    return f


def I(*fs, k=0.0):
    def f(P):
        d = -fs[0](P)
        for g in fs[1:]:
            d = smin(d, -g(P), k)
        return -d
    return f


def D(a, *bs, k=0.0):
    return I(a, *[neg_(b) for b in bs], k=k)


def neg_(f):
    return lambda P: -f(P)


def off(f, g):
    """Grow by g."""
    return lambda P: f(P) - g


def bump(f, h):
    """Push the surface out by h(P); keep the slope of h well below 1."""
    return lambda P: f(P) - h(P)


def groove(f, g, w=0.45, depth=0.7):
    """Panel line where the field g crosses zero."""
    return lambda P: f(P) + depth * np.exp(-(g(P) / w) ** 4)


def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mirror(f):
    """Both halves from the shape at x > 0."""
    def g(P):
        Q = P.copy()
        Q[:, 0] = np.abs(Q[:, 0])
        return f(Q)
    return g


def flip(f):
    """Shape mirrored to the other side."""
    return lambda P: f(P * A(-1, 1, 1))


# ---------------------------------------------------------------- frames
def rot(rx=0, ry=0, rz=0):
    a, b, c = np.radians([rx, ry, rz])
    X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return Z @ Y @ X


def frame(c=(0, 0, 0), rx=0, ry=0, rz=0):
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = rot(rx, ry, rz), c
    return m


def loc4(loc):
    from .geo import _mat
    return np.array(_mat(loc), float)


def at(m, f):
    """Field f placed with the 4x4 frame m (rotation, uniform scale, shift)."""
    s = F(np.linalg.norm(m[:3, 0]))
    R, t = (m[:3, :3] / s ** 2).astype(F), m[:3, 3].astype(F)
    return lambda P: f((P - t) @ R) * s


def pts_at(m, pts):
    return np.asarray(pts, float) @ m[:3, :3].T + m[:3, 3]


# ---------------------------------------------------------------- shapes
def sph(c, r):
    c = A(*c)
    return lambda P: np.sqrt(((P - c) ** 2).sum(1)) - r


def ell(c, r, rx=0, ry=0, rz=0):
    c, r, R = A(*c), A(*r), rot(rx, ry, rz).astype(F)

    def f(P):
        q = (P - c) @ R
        k0 = np.sqrt(((q / r) ** 2).sum(1))
        k1 = np.sqrt(((q / (r * r)) ** 2).sum(1))
        return np.where(k0 < 0.05, -r.min(), k0 * (k0 - 1) / np.maximum(k1, 1e-6))
    return f


def cap(a, b, ra, rb=None):
    """Limb with round ends."""
    rb = ra if rb is None else rb
    a, b = A(*a), A(*b)
    ab = b - a
    L = float(ab @ ab)

    def f(P):
        t = np.clip((P - a) @ ab / L, 0, 1)
        return np.sqrt(((P - a - t[:, None] * ab) ** 2).sum(1)) - (ra + (rb - ra) * t)
    return f


def rbox(c, half, r=1.0, rx=0, ry=0, rz=0):
    c, h, R = A(*c), A(*half) - F(r), rot(rx, ry, rz).astype(F)

    def f(P):
        q = np.abs((P - c) @ R) - h
        return np.sqrt((np.maximum(q, 0) ** 2).sum(1)) + np.minimum(q.max(1), 0) - r
    return f


def plane(p, n):
    """Everything behind the plane through p with outward normal n."""
    n = A(*n) / F(np.linalg.norm(n))
    d = F(n @ A(*p))
    return lambda P: P @ n - d


def poly(pts, r=0.8):
    """Convex block through pts with softened edges."""
    e = _eqs(np.asarray(pts, float))
    N, d = e[:, :3].T.astype(F), e[:, 3].astype(F)

    def f(P):
        q = P @ N + d
        m = q.max(1)
        if r <= 0:
            return m
        near = m > -4 * r
        out = m.copy()
        s = np.partition(q[near], -3, axis=1)[:, -3:]
        a = smin(-s[:, 2], -s[:, 1], 1.7 * r)
        out[near] = -smin(a, -s[:, 0], 1.7 * r)
        return out
    return f


def flat(outline, half, r=2.0, n=6):
    """Cushion with a smooth outline in the x-z plane, thickness 2 * half along y, edges rounded by r."""
    o = np.asarray(outline, float)
    q = []
    for i in range(len(o)):
        a, b, c, d = o[i - 1], o[i], o[(i + 1) % len(o)], o[(i + 2) % len(o)]
        for t in np.arange(n) / n:
            q.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    q = np.array(q)

    def f(P):
        X = P[:, [0, 2]]
        d = np.full(len(X), 1e9, F)
        ins = np.zeros(len(X), bool)
        for a, b in zip(q, np.roll(q, -1, 0)):
            e = (b - a).astype(F)
            w = X - a.astype(F)
            t = np.clip(w @ e / (e @ e), 0, 1)
            d = np.minimum(d, np.sqrt(((w - t[:, None] * e) ** 2).sum(1)))
            up = (a[1] > X[:, 1]) != (b[1] > X[:, 1])
            ins ^= up & (X[:, 0] < (b[0] - a[0]) * (X[:, 1] - a[1]) / (b[1] - a[1] + 1e-9) + a[0])
        u = np.where(ins, -d, d) + r
        v = np.abs(P[:, 1]) - half + r
        return np.minimum(np.maximum(u, v), 0) + np.sqrt(np.maximum(u, 0) ** 2 + np.maximum(v, 0) ** 2) - r
    return f


def spline(path, radii, n=10):
    """Smooth resampling of a path with radii (Catmull-Rom)."""
    p = np.c_[np.asarray(path, float), np.asarray(radii, float)]
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(p) - 2):
        for t in np.arange(n) / n:
            a, b, c, d = p[i - 1:i + 3]
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    out.append(p[-2])
    q = np.array(out)
    return q[:, :3], np.maximum(q[:, 3], 0.05)


class Tube:
    """Round body along a smooth path. ``uv`` gives (length, angle, radius) for textures."""

    def __init__(self, path, radii, n=6, squash=1.0, up=(0, 0, 1)):
        self.p, self.r = spline(path, radii, n)
        self.sq = squash
        self.up = np.asarray(up, float)
        self.s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(self.p, axis=0), axis=1))]

    def raw(self, P):
        best = np.full(len(P), 1e9, F)
        idx = np.zeros(len(P), np.int32)
        tt = np.zeros(len(P), F)
        for i in range(len(self.p) - 1):
            a, ab = self.p[i].astype(F), (self.p[i + 1] - self.p[i]).astype(F)
            t = np.clip((P - a) @ ab / F(max(ab @ ab, 1e-9)), 0, 1)
            q = P - a - t[:, None] * ab
            if self.sq != 1.0:
                u = self._up(i).astype(F)
                q = q + (q @ u)[:, None] * u * F(1 / self.sq - 1)
            d = np.sqrt((q * q).sum(1)) - (self.r[i] + (self.r[i + 1] - self.r[i]) * t)
            m = d < best
            best[m], idx[m], tt[m] = d[m], i, t[m]
        return best, idx, tt

    def _up(self, i):
        d = self.p[i + 1] - self.p[i]
        d = d / np.linalg.norm(d)
        u = self.up - (self.up @ d) * d
        return u / max(np.linalg.norm(u), 1e-6)

    def __call__(self, P):
        d = self.raw(P)[0]
        return d * F(min(self.sq, 1.0))

    def uv(self, P):
        _, i, t = self.raw(P)
        d = np.diff(self.p, axis=0)
        d /= np.linalg.norm(d, axis=1)[:, None]
        ups = np.array([self._up(j) for j in range(len(d))])
        side = np.cross(d, ups)
        c = self.p[i] + (self.p[i + 1] - self.p[i]) * t[:, None]
        q = P - c
        ang = np.arctan2((q * side[i]).sum(1), (q * ups[i]).sum(1))
        return (self.s[i] + (self.s[i + 1] - self.s[i]) * t).astype(F), ang.astype(F), (self.r[i] + (self.r[i + 1] - self.r[i]) * t).astype(F)


def scales(u, v, size, lift=0.7):
    """Overlapping rounded scales; u runs from root to tip, v across, both in mm."""
    out = np.full(u.shape, -9.0, F)
    w = size * 0.92
    base = np.floor(u / size)
    for k in (0, 1, 2):                     # rows that can cover this point
        row = base - k + 1
        shift = np.mod(row, 2) * 0.5
        col = np.round(v / w - shift) + shift
        du, dv = u - row * size, (v - col * w) / (0.60 * w)
        tip = size * 1.15 * np.sqrt(np.maximum(1 - dv * dv, 0))
        inside = (du >= -size * 0.6) & (du < tip)
        ridge = 0.25 * lift * np.exp(-(dv * 4) ** 2)
        edge = np.clip((tip - du) / 0.9, 0, 1) * np.clip((1.02 - np.abs(dv)) / 0.12, 0, 1)        # rounded lip, prints cleanly
        h = np.where(inside, (lift * (0.3 + 0.7 * np.clip((du + size * .6) / (size * 1.75), 0, 1)) + ridge) * edge * (2 - edge), 0.0)
        out = np.maximum(out, h)
    return np.maximum(out, 0.0).astype(F)


# ---------------------------------------------------------------- meshing
_POOL = ThreadPoolExecutor(4)


def _eval(f, P, n=60000):
    parts = [P[i:i + n] for i in range(0, len(P), n)]
    return np.concatenate(list(_POOL.map(lambda q: np.asarray(f(q), F), parts))) if len(parts) > 1 else np.asarray(f(P), F)


def carve(f, lo, hi, h=None, tol=None, slack=1.6, n_bodies=1):
    """Closed solid of a field inside the box lo..hi."""
    h = h or QUALITY["h"]
    tol = QUALITY["tol"] if tol is None else tol
    lo, hi = np.asarray(lo, float) - 2 * h, np.asarray(hi, float) + 2 * h
    m = 4
    nb = np.ceil((hi - lo) / (m * h)).astype(int)
    H = m * h
    g = [lo[i] + H * (np.arange(nb[i]) + 0.5) - 0.5 * h for i in range(3)]
    C = np.stack(np.meshgrid(*g, indexing="ij"), -1).reshape(-1, 3).astype(F)
    c = _eval(f, C)
    act = np.abs(c) < H * 0.87 * slack + 0.8
    n = nb * m
    vol = np.repeat(np.repeat(np.repeat(c.reshape(nb), m, 0), m, 1), m, 2)
    ids = np.argwhere(act.reshape(nb))
    o = np.stack(np.meshgrid(*[np.arange(m)] * 3, indexing="ij"), -1).reshape(-1, 3)
    for s in range(0, len(ids), 20000):
        ix = (ids[s:s + 20000, None] * m + o[None]).reshape(-1, 3)
        vol[ix[:, 0], ix[:, 1], ix[:, 2]] = _eval(f, (lo + ix * h).astype(F))
    for ax in range(3):         # close the box
        for e in (0, n[ax] - 1):
            sl = [slice(None)] * 3
            sl[ax] = e
            vol[tuple(sl)] = np.maximum(vol[tuple(sl)], 0.3 * h)
    if vol.min() >= 0:
        return md.Manifold()
    vol[np.abs(vol) < 1e-4] = 1e-4
    v, t, _, _ = marching_cubes(vol, 0.0, spacing=(h, h, h), gradient_direction="ascent")
    M = md.Manifold(md.Mesh((v + lo).astype(F), t.astype(np.uint32)))
    if M.status() != md.Error.NoError:
        raise ValueError(f"mesh: {M.status()}")
    if M.volume() < 0:
        M = md.Manifold(md.Mesh((v + lo).astype(F), t[:, ::-1].astype(np.uint32)))
    return keep(M.simplify(tol), n_bodies)


# ---------------------------------------------------------------- mesh solids
def _eqs(pts):
    h = ConvexHull(pts)
    out = []
    for e in h.equations:
        if not any(e[:3] @ q[:3] > 1 - 1e-7 and abs(e[3] - q[3]) < 1e-3 for q in out):
            out.append(e)
    return np.array(out)


def hullm(pts):
    return md.Manifold.hull_points(np.asarray(pts, F))


def block(pts, c=0.6, g=0.0):
    """Convex armour block with bevelled edges (c mm wide), grown by g."""
    pts = np.asarray(pts, float)
    e = _eqs(pts)
    e[:, 3] -= g
    ctr = pts.mean(0)
    P = HalfspaceIntersection(e, ctr).intersections
    if c > 0:
        on = np.abs(P @ e[:, :3].T + e[:, 3]) < 1e-4
        ext = []
        for i in range(len(e)):
            for j in range(i):
                if (on[:, i] & on[:, j]).sum() >= 2:
                    n = e[i, :3] + e[j, :3]
                    L = np.linalg.norm(n)
                    if L > 1.93 or L < 0.3:         # nearly flat or knife edge
                        continue
                    n /= L
                    s = P[on[:, i] & on[:, j]]
                    depth = c * 0.5 * L / 2 * 1.0
                    ext.append([*n, -(s @ n).max() + depth])
        if ext:
            P = HalfspaceIntersection(np.vstack([e, ext]), ctr).intersections
    return hullm(P)


def sm(c, r, n=40):
    return md.Manifold.sphere(r, n).translate(tuple(map(float, c)))


def rhull(centres, r, n=24):
    """Hull of balls: a block with round edges."""
    return md.Manifold.batch_hull([sm(c, r, n) for c in centres])


def cylm(p, d, r, h, r2=None, n=0):
    d = np.asarray(d, float) / np.linalg.norm(d)
    n = n or int(max(24, min(160, r * 12)))
    c = md.Manifold.cylinder(float(h), float(r), float(r if r2 is None else r2), n)
    x = np.cross((0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0), d)
    x /= np.linalg.norm(x)
    return c.transform(np.c_[x, np.cross(d, x), d, np.asarray(p, float)])


def boxm(x0, x1, y0, y1, z0, z1):
    return md.Manifold.cube((float(x1 - x0), float(y1 - y0), float(z1 - z0))).translate((float(x0), float(y0), float(z0)))


def place(m, M):
    return M.transform(np.asarray(m, float)[:3])


def flipm(M):
    return M.mirror((1, 0, 0))


def add(*ms):
    ms = [m for m in ms if m is not None]
    return md.Manifold.batch_boolean(ms, md.OpType.Add)


def sub(a, *bs):
    bs = [b for b in bs if b is not None]
    return a - md.Manifold.batch_boolean(bs, md.OpType.Add) if bs else a


def keep(M, n=1):
    """The n largest bodies."""
    c = sorted(M.decompose(), key=lambda s: -s.volume())
    return c[0] if n == 1 else add(*c[:n])


def exact(shape, tol=0.03, ang=0.15):
    """CadQuery solid (exact openings, bosses, mocks) as a mesh solid."""
    if isinstance(shape, md.Manifold):
        return shape
    import trimesh
    out = []
    for s in shape.Solids():
        v, f = s.tessellate(tol, ang)
        t = trimesh.Trimesh(np.array([p.toTuple() for p in v]), np.array(f), process=False)
        t.merge_vertices(digits_vertex=5)
        t.update_faces(t.nondegenerate_faces())
        if t.volume < 0:
            t.invert()
        m = md.Manifold(md.Mesh(t.vertices.astype(F), t.faces.astype(np.uint32)))
        if m.is_empty():
            raise ValueError("not a closed solid")
        out.append(m)
    return out[0] if len(out) == 1 else add(*out)


def lathe(profile, n=96):
    """Turned part: profile = (radius, z) points."""
    return md.Manifold.revolve(md.CrossSection([np.asarray(profile, F)]), n)


def extrude(poly2, z0, z1, taper=1.0):
    return md.Manifold.extrude(md.CrossSection([np.asarray(poly2, F)]), float(z1 - z0), scale_top=(taper, taper)).translate((0, 0, float(z0)))


def tris(M):
    m = M.to_mesh()
    return np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts)
