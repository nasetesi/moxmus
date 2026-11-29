' Movinite Roku 0.1.3: byte-mode QR (ECC M, versions 1-10) for the pair-screen URL.
' Painted as SceneGraph rectangles. ASCII-only; safe to call from the render thread.

function QrFill(n as Integer, val as Integer) as Object
    a = []
    i = 0
    while i < n
        a.Push(val)
        i = i + 1
    end while
    return a
end function

function QrShl(v as Integer, n as Integer) as Integer
    i = 0
    while i < n
        v = v * 2
        i = i + 1
    end while
    return v
end function

function QrShr(v as Integer, n as Integer) as Integer
    i = 0
    while i < n
        v = Int(v / 2)
        i = i + 1
    end while
    return v
end function

function QrBit(v as Integer, i as Integer) as Integer
    return QrShr(v, i) mod 2
end function

function QrXor(a as Integer, b as Integer) as Integer
    ' (a or b) - (a and b) is bitwise xor, and avoids the xor token
    return (a or b) - (a and b)
end function

function QrOr(a as Integer, b as Integer) as Integer
    return a or b
end function

function QrBytes(text as String) as Object
    out = []
    i = 1
    n = Len(text)
    while i <= n
        cp = Asc(Mid(text, i, 1))
        if cp < 128
            out.Push(cp)
        else
            u = Utf8Bytes(cp)
            j = 0
            while j < u.Count()
                out.Push(u[j])
                j = j + 1
            end while
        end if
        i = i + 1
    end while
    return out
end function

function QrGf() as Object
    exp = QrFill(512, 0)
    lg = QrFill(256, 0)
    x = 1
    i = 0
    while i < 255
        exp[i] = x
        lg[x] = i
        x = x * 2
        if x >= 256 then x = QrXor(x, 285)
        i = i + 1
    end while
    i = 255
    while i < 512
        exp[i] = exp[i - 255]
        i = i + 1
    end while
    return { exp: exp, lg: lg }
end function

function QrMul(gf as Object, a as Integer, b as Integer) as Integer
    if a = 0 or b = 0 then return 0
    return gf.exp[gf.lg[a] + gf.lg[b]]
end function

function QrRsGen(gf as Object, eccn as Integer) as Object
    gen = [1]
    i = 0
    while i < eccn
        nxt = QrFill(gen.Count() + 1, 0)
        j = 0
        while j < gen.Count()
            nxt[j] = QrXor(nxt[j], gen[j])
            nxt[j + 1] = QrXor(nxt[j + 1], QrMul(gf, gen[j], gf.exp[i]))
            j = j + 1
        end while
        gen = nxt
        i = i + 1
    end while
    return gen
end function

function QrRsEncode(gf as Object, data as Object, eccn as Integer) as Object
    gen = QrRsGen(gf, eccn)
    ecc = QrFill(eccn, 0)
    i = 0
    while i < data.Count()
        factor = QrXor(data[i], ecc[0])
        k = 0
        while k < eccn - 1
            ecc[k] = ecc[k + 1]
            k = k + 1
        end while
        ecc[eccn - 1] = 0
        if factor <> 0
            j = 0
            while j < eccn
                ecc[j] = QrXor(ecc[j], QrMul(gf, gen[j + 1], factor))
                j = j + 1
            end while
        end if
        i = i + 1
    end while
    return ecc
end function

function QrEccM(version as Integer) as Object
    ' n1, d1, n2, d2, ecc per block
    if version = 1 then return [1, 16, 0, 0, 10]
    if version = 2 then return [1, 28, 0, 0, 16]
    if version = 3 then return [1, 44, 0, 0, 26]
    if version = 4 then return [2, 32, 0, 0, 18]
    if version = 5 then return [2, 43, 0, 0, 24]
    if version = 6 then return [4, 27, 0, 0, 16]
    if version = 7 then return [4, 31, 0, 0, 18]
    if version = 8 then return [2, 38, 2, 39, 22]
    if version = 9 then return [3, 36, 2, 37, 22]
    return [4, 43, 1, 44, 26]
end function

function QrRemainder(version as Integer) as Integer
    if version >= 2 and version <= 6 then return 7
    return 0
end function

function QrAlignPos(version as Integer) as Object
    if version = 1 then return []
    if version = 2 then return [6, 18]
    if version = 3 then return [6, 22]
    if version = 4 then return [6, 26]
    if version = 5 then return [6, 30]
    if version = 6 then return [6, 34]
    if version = 7 then return [6, 22, 38]
    if version = 8 then return [6, 24, 42]
    if version = 9 then return [6, 26, 46]
    return [6, 28, 50]
end function

function QrSize(version as Integer) as Integer
    return 17 + 4 * version
end function

function QrVersionFor(nbytes as Integer) as Integer
    v = 1
    while v <= 10
        ev = QrEccM(v)
        dataCw = ev[0] * ev[1] + ev[2] * ev[3]
        if v <= 9 then lenBits = 8 else lenBits = 16
        needBits = 4 + lenBits + 8 * nbytes + 4
        needCw = Int((needBits + 7) / 8)
        if needCw <= dataCw then return v
        v = v + 1
    end while
    return 0
end function

function QrEncodeData(data as Object, version as Integer) as Object
    ev = QrEccM(version)
    dataCw = ev[0] * ev[1] + ev[2] * ev[3]
    bits = []
    if version <= 9 then lenBits = 8 else lenBits = 16
    QrPushBits(bits, 4, 4)
    QrPushBits(bits, data.Count(), lenBits)
    i = 0
    while i < data.Count()
        QrPushBits(bits, data[i], 8)
        i = i + 1
    end while
    room = dataCw * 8 - bits.Count()
    term = 4
    if room < term then term = room
    QrPushBits(bits, 0, term)
    while (bits.Count() mod 8) <> 0
        bits.Push(0)
    end while
    pad = 236
    while Int(bits.Count() / 8) < dataCw
        QrPushBits(bits, pad, 8)
        if pad = 236 then pad = 17 else pad = 236
    end while
    cw = []
    i = 0
    while i < dataCw * 8
        b = 0
        k = 0
        while k < 8
            b = b * 2 + bits[i + k]
            k = k + 1
        end while
        cw.Push(b)
        i = i + 8
    end while
    return cw
end function

sub QrPushBits(bits as Object, val as Integer, n as Integer)
    i = n - 1
    while i >= 0
        bits.Push(QrBit(val, i))
        i = i - 1
    end while
end sub

function QrEccStream(gf as Object, dataCw as Object, version as Integer) as Object
    ev = QrEccM(version)
    n1 = ev[0]
    d1 = ev[1]
    n2 = ev[2]
    d2 = ev[3]
    eccn = ev[4]
    blocks = []
    i = 0
    b = 0
    while b < n1
        blk = []
        k = 0
        while k < d1
            blk.Push(dataCw[i])
            i = i + 1
            k = k + 1
        end while
        blocks.Push(blk)
        b = b + 1
    end while
    b = 0
    while b < n2
        blk = []
        k = 0
        while k < d2
            blk.Push(dataCw[i])
            i = i + 1
            k = k + 1
        end while
        blocks.Push(blk)
        b = b + 1
    end while
    eccs = []
    b = 0
    while b < blocks.Count()
        eccs.Push(QrRsEncode(gf, blocks[b], eccn))
        b = b + 1
    end while
    out = []
    maxd = d1
    if d2 > maxd then maxd = d2
    k = 0
    while k < maxd
        b = 0
        while b < blocks.Count()
            if k < blocks[b].Count() then out.Push(blocks[b][k])
            b = b + 1
        end while
        k = k + 1
    end while
    k = 0
    while k < eccn
        b = 0
        while b < eccs.Count()
            out.Push(eccs[b][k])
            b = b + 1
        end while
        k = k + 1
    end while
    return out
end function

sub QrPlaceFinder(grid as Object, reserved as Object, n as Integer, r0 as Integer, c0 as Integer)
    pat = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    dr = 0
    while dr < 7
        dc = 0
        while dc < 7
            r = r0 + dr
            c = c0 + dc
            if Mid(pat[dr], dc + 1, 1) = "1" then grid[r * n + c] = 1 else grid[r * n + c] = 0
            reserved[r * n + c] = 1
            dc = dc + 1
        end while
        dr = dr + 1
    end while
    if r0 = 0 and c0 = 0
        i = 0
        while i < 8
            grid[7 * n + i] = 0
            reserved[7 * n + i] = 1
            grid[i * n + 7] = 0
            reserved[i * n + 7] = 1
            i = i + 1
        end while
    else if r0 = 0 and c0 > 0
        i = 0
        while i < 8
            grid[7 * n + (c0 - 1 + i)] = 0
            reserved[7 * n + (c0 - 1 + i)] = 1
            grid[i * n + (c0 - 1)] = 0
            reserved[i * n + (c0 - 1)] = 1
            i = i + 1
        end while
    else
        i = 0
        while i < 8
            grid[(r0 - 1) * n + i] = 0
            reserved[(r0 - 1) * n + i] = 1
            grid[(r0 - 1 + i) * n + 7] = 0
            reserved[(r0 - 1 + i) * n + 7] = 1
            i = i + 1
        end while
    end if
end sub

sub QrPlaceTiming(grid as Object, reserved as Object, n as Integer)
    i = 8
    while i < n - 8
        if (i mod 2) = 0 then v = 1 else v = 0
        grid[6 * n + i] = v
        reserved[6 * n + i] = 1
        grid[i * n + 6] = v
        reserved[i * n + 6] = 1
        i = i + 1
    end while
end sub

sub QrPlaceAlign(grid as Object, reserved as Object, n as Integer, version as Integer)
    aln = QrAlignPos(version)
    if aln.Count() = 0 then return
    pat = ["11111", "10001", "10101", "10001", "11111"]
    a = 0
    while a < aln.Count()
        b = 0
        while b < aln.Count()
            r0 = aln[a]
            c0 = aln[b]
            skip = false
            if r0 <= 6 and c0 <= 6 then skip = true
            if r0 <= 6 and c0 >= n - 7 then skip = true
            if r0 >= n - 7 and c0 <= 6 then skip = true
            if not skip
                dr = -2
                while dr <= 2
                    dc = -2
                    while dc <= 2
                        r = r0 + dr
                        c = c0 + dc
                        if Mid(pat[dr + 2], dc + 3, 1) = "1" then grid[r * n + c] = 1 else grid[r * n + c] = 0
                        reserved[r * n + c] = 1
                        dc = dc + 1
                    end while
                    dr = dr + 1
                end while
            end if
            b = b + 1
        end while
        a = a + 1
    end while
end sub

sub QrReserveFormat(reserved as Object, n as Integer)
    i = 0
    while i < 9
        reserved[8 * n + i] = 1
        reserved[i * n + 8] = 1
        i = i + 1
    end while
    i = 0
    while i < 8
        reserved[8 * n + (n - 1 - i)] = 1
        reserved[(n - 1 - i) * n + 8] = 1
        i = i + 1
    end while
end sub

sub QrReserveVersion(reserved as Object, n as Integer, version as Integer)
    if version < 7 then return
    i = 0
    while i < 6
        j = 0
        while j < 3
            reserved[i * n + (n - 11 + j)] = 1
            reserved[(n - 11 + j) * n + i] = 1
            j = j + 1
        end while
        i = i + 1
    end while
end sub

function QrMaskBit(mask as Integer, r as Integer, c as Integer) as Boolean
    if mask = 0 then return ((r + c) mod 2) = 0
    if mask = 1 then return (r mod 2) = 0
    if mask = 2 then return (c mod 3) = 0
    if mask = 3 then return ((r + c) mod 3) = 0
    if mask = 4 then return ((Int(r / 2) + Int(c / 3)) mod 2) = 0
    rc = r * c
    if mask = 5 then return ((rc mod 2) + (rc mod 3)) = 0
    if mask = 6 then return (((rc mod 2) + (rc mod 3)) mod 2) = 0
    return ((((r + c) mod 2) + (rc mod 3)) mod 2) = 0
end function

sub QrPlaceData(grid as Object, reserved as Object, n as Integer, stream as Object, remainder as Integer, mask as Integer)
    bits = []
    i = 0
    while i < stream.Count()
        k = 7
        while k >= 0
            bits.Push(QrBit(stream[i], k))
            k = k - 1
        end while
        i = i + 1
    end while
    i = 0
    while i < remainder
        bits.Push(0)
        i = i + 1
    end while
    bi = 0
    upward = true
    c = n - 1
    while c > 0
        if c = 6 then c = c - 1
        if upward then r = n - 1 else r = 0
        done = false
        while not done
            dc = 0
            while dc >= -1
                cc = c + dc
                if reserved[r * n + cc] = 0
                    bit = 0
                    if bi < bits.Count() then bit = bits[bi]
                    bi = bi + 1
                    if QrMaskBit(mask, r, cc) then bit = QrXor(bit, 1)
                    grid[r * n + cc] = bit
                end if
                dc = dc - 1
            end while
            if upward
                r = r - 1
                if r < 0 then done = true
            else
                r = r + 1
                if r >= n then done = true
            end if
        end while
        if upward then upward = false else upward = true
        c = c - 2
    end while
end sub

function QrFormatBits(mask as Integer) as Integer
    data = mask
    remn = QrShl(data, 10)
    gen = 1335
    i = 4
    while i >= 0
        if QrBit(remn, i + 10) = 1 then remn = QrXor(remn, QrShl(gen, i))
        i = i - 1
    end while
    bits = QrOr(QrShl(data, 10), remn)
    return QrXor(bits, 21522)
end function

sub QrSetBit(grid as Object, n as Integer, r as Integer, c as Integer, bits as Integer, i as Integer)
    grid[r * n + c] = QrBit(bits, i)
end sub

sub QrPlaceFormat(grid as Object, n as Integer, mask as Integer)
    bits = QrFormatBits(mask)
    i = 0
    while i < 6
        QrSetBit(grid, n, i, 8, bits, i)
        i = i + 1
    end while
    QrSetBit(grid, n, 7, 8, bits, 6)
    QrSetBit(grid, n, 8, 8, bits, 7)
    QrSetBit(grid, n, 8, 7, bits, 8)
    i = 9
    while i < 15
        QrSetBit(grid, n, 8, 14 - i, bits, i)
        i = i + 1
    end while
    i = 0
    while i < 8
        QrSetBit(grid, n, 8, n - 1 - i, bits, i)
        i = i + 1
    end while
    i = 8
    while i < 15
        QrSetBit(grid, n, n - 15 + i, 8, bits, i)
        i = i + 1
    end while
end sub

function QrVersionBits(version as Integer) as Integer
    remn = QrShl(version, 12)
    gen = 7973
    i = 5
    while i >= 0
        if QrBit(remn, i + 12) = 1 then remn = QrXor(remn, QrShl(gen, i))
        i = i - 1
    end while
    return QrOr(QrShl(version, 12), remn)
end function

sub QrPlaceVersion(grid as Object, n as Integer, version as Integer)
    if version < 7 then return
    bits = QrVersionBits(version)
    k = 0
    i = 0
    while i < 6
        j = 0
        while j < 3
            bit = QrBit(bits, k)
            k = k + 1
            grid[i * n + (n - 11 + j)] = bit
            grid[(n - 11 + j) * n + i] = bit
            j = j + 1
        end while
        i = i + 1
    end while
end sub

sub QrPenAdd(hist as Object, runlen as Integer, n as Integer)
    if hist[0] = 0 then runlen = runlen + n
    i = 6
    while i > 0
        hist[i] = hist[i - 1]
        i = i - 1
    end while
    hist[0] = runlen
end sub

function QrPenFinder(hist as Object) as Integer
    a = hist[1]
    if a <= 0 then return 0
    core = (hist[2] = a) and (hist[4] = a) and (hist[5] = a) and (hist[3] = a * 3)
    if not core then return 0
    out = 0
    if hist[0] >= a * 4 and hist[6] >= a then out = out + 1
    if hist[6] >= a * 4 and hist[0] >= a then out = out + 1
    return out
end function

function QrPenTerminate(color as Integer, runlen as Integer, hist as Object, n as Integer) as Integer
    if color = 1
        QrPenAdd(hist, runlen, n)
        runlen = 0
    end if
    runlen = runlen + n
    QrPenAdd(hist, runlen, n)
    return QrPenFinder(hist)
end function

function QrPenalty(grid as Object, n as Integer) as Integer
    score = 0
    pass = 0
    while pass < 2
        line = 0
        while line < n
            color = 0
            runLen = 0
            hist = QrFill(7, 0)
            i = 0
            while i < n
                if pass = 0 then v = grid[line * n + i] else v = grid[i * n + line]
                if v = color
                    runLen = runLen + 1
                    if runLen = 5 then score = score + 3
                    if runLen > 5 then score = score + 1
                else
                    QrPenAdd(hist, runLen, n)
                    if color = 0 then score = score + QrPenFinder(hist) * 40
                    color = v
                    runLen = 1
                end if
                i = i + 1
            end while
            score = score + QrPenTerminate(color, runLen, hist, n) * 40
            line = line + 1
        end while
        pass = pass + 1
    end while
    r = 0
    while r < n - 1
        c = 0
        while c < n - 1
            v = grid[r * n + c]
            if v = grid[r * n + c + 1] and v = grid[(r + 1) * n + c] and v = grid[(r + 1) * n + c + 1] then score = score + 3
            c = c + 1
        end while
        r = r + 1
    end while
    dark = 0
    i = 0
    while i < grid.Count()
        if grid[i] = 1 then dark = dark + 1
        i = i + 1
    end while
    total = n * n
    k = Int((Abs(dark * 20 - total * 10) + total - 1) / total) - 1
    score = score + k * 10
    return score
end function

function QrBuildMask(n as Integer, version as Integer, stream as Object, mask as Integer) as Object
    grid = QrFill(n * n, -1)
    reserved = QrFill(n * n, 0)
    QrPlaceFinder(grid, reserved, n, 0, 0)
    QrPlaceFinder(grid, reserved, n, 0, n - 7)
    QrPlaceFinder(grid, reserved, n, n - 7, 0)
    QrPlaceTiming(grid, reserved, n)
    QrPlaceAlign(grid, reserved, n, version)
    grid[(n - 8) * n + 8] = 1
    reserved[(n - 8) * n + 8] = 1
    QrReserveFormat(reserved, n)
    QrReserveVersion(reserved, n, version)
    QrPlaceData(grid, reserved, n, stream, QrRemainder(version), mask)
    QrPlaceFormat(grid, n, mask)
    QrPlaceVersion(grid, n, version)
    return grid
end function

function QrEncode(text as String) as Object
    if text = "" then return invalid
    data = QrBytes(text)
    version = QrVersionFor(data.Count())
    if version = 0 then return invalid
    n = QrSize(version)
    gf = QrGf()
    dataCw = QrEncodeData(data, version)
    stream = QrEccStream(gf, dataCw, version)
    best = invalid
    bestScore = 1000000000
    bestMask = 0
    mask = 0
    while mask < 8
        grid = QrBuildMask(n, version, stream, mask)
        sc = QrPenalty(grid, n)
        if sc < bestScore
            bestScore = sc
            best = grid
            bestMask = mask
        end if
        mask = mask + 1
    end while
    return { version: version, size: n, mask: bestMask, modules: best }
end function

sub QrClear(holder as Object)
    if holder = invalid then return
    while holder.GetChildCount() > 0
        holder.RemoveChildIndex(0)
    end while
end sub

function QrPaint(holder as Object, text as String, boxSize as Integer) as Boolean
    QrClear(holder)
    enc = QrEncode(text)
    if enc = invalid or enc.modules = invalid then return false
    n = enc.size
    qn = n + 8
    cell = Int(boxSize / qn)
    if cell < 2 then return false
    used = cell * qn
    ox = Int((boxSize - used) / 2)
    oy = ox
    i = 0
    while i < n * n
        if enc.modules[i] = 1
            r = Int(i / n)
            c = i - r * n
            rec = CreateObject("roSGNode", "Rectangle")
            rec.width = cell
            rec.height = cell
            rec.color = "0x000000FF"
            rec.translation = [ox + (c + 4) * cell, oy + (r + 4) * cell]
            holder.AppendChild(rec)
        end if
        i = i + 1
    end while
    return true
end function
