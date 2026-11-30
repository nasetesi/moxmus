function AppVersion() as String
    return "1.0.20"
end function

function DebugFocus() as Boolean
    if m.global <> invalid and m.global.debugFocus = true then return true
    return false
end function

sub FocusLog(msg as String)
    if not DebugFocus() then return
    print "[movinite-focus] " + msg
end sub

' Android TV (tv-plex.js): typography is sized against a 1920x1080 layout,
' title = max(110, round(h * 0.11)) = 119px at 1080p, weight 800.
function TvTitleSize() as Integer
    return 119
end function

function TvFactsSize() as Integer
    ' max(24, title * 0.28) = 33
    return 33
end function

function TvPlotSize() as Integer
    ' max(22, title * 0.22) = 26
    return 26
end function

function UiTitleFont() as Object
    return PkgFont("NotoSans-ExtraBold.ttf", 46)
end function

function UiInputFont() as Object
    return PkgFont("NotoSans-SemiBold.ttf", 34)
end function

function UiKeyFont() as Object
    return PkgFont("NotoSans-SemiBold.ttf", 28)
end function

function UiBodyFont() as Object
    return PkgFont("NotoSans-Regular.ttf", 26)
end function

function PkgFont(fileName as String, size as Integer) as Object
    f = CreateObject("roSGNode", "Font")
    if f = invalid then return invalid
    f.uri = "pkg:/fonts/" + fileName
    f.size = size
    return f
end function

function HeroTitleFont() as Object
    return PkgFont("NotoSans-ExtraBold.ttf", TvTitleSize())
end function

function HeroFactsFont() as Object
    return PkgFont("NotoSans-SemiBold.ttf", TvFactsSize())
end function

function HeroPlotFont() as Object
    return PkgFont("NotoSans-Regular.ttf", TvPlotSize())
end function

sub ApplyFont(node as Object, font as Object)
    if node <> invalid and font <> invalid then node.font = font
end sub

' The Scene default clear on some firmwares is a saturated blue, the same
' colour as a failed Poster. Every screen already paints a dark Rectangle, but
' Settings is mostly empty so that default showed through (t437u). Pin the
' scene itself to the app background and drop any backgroundURI.
sub ApplySceneBackground(node as Object)
    if node = invalid then return
    sc = node.GetScene()
    if sc = invalid then return
    sc.backgroundURI = ""
    sc.backgroundColor = "0x0F1115FF"
end sub

' Remux delivery is OFF. Re-enabled in 0.1.44 against server 2.6.8, which fixed the
' HEVC playlist (seg%d.ts with no #EXT-X-MAP, so the player got fMP4 fragments with no
' init segment). It still fails: the playlist request itself errors in about half a
' second - too fast for ffmpeg to have started - so something upstream of the muxer is
' still wrong. Off again in 0.1.45 at the user's call; the fast failure at least means
' the fallback to transcoding costs no real wait now. Do not flip this back to true
' without a title that demonstrably plays through remux end to end.
function RemuxEnabled() as Boolean
    return false
end function

' Wrap a long title onto at most two lines, shrinking the ExtraBold face until it
' fits. Shared by the home hero and the details page: the hero had this from 1.0.2
' while details kept a fixed font, so "The Lord of the Rings: The Fellowship of the
' Ring" was ellipsized there and not on the home screen.
'
' `nodes` is the real label plus its shadow copies - they must all take the same
' font, or the drop shadow drifts out from under the text.
' maxLines 2 is the hero/details treatment: wrap onto a second row, shrinking the
' face until it fits. maxLines 1 is for places with no vertical room (the player HUD
' sits 52px above its meta line) - there the title shrinks instead of wrapping, but
' it still never gets cut off. `face` and `sizes` let a smaller context use its own
' ladder rather than starting at 119px.
function FitTitleLabels(nodes as Object, title as String, w as Integer, maxLines = 2 as Integer, sizes = invalid as Dynamic, face = "NotoSans-ExtraBold.ttf" as String) as Integer
    if type(sizes) <> "roArray" or sizes.Count() = 0
        sizes = [119, 104, 92, 80, 70, 60, 52]
    end if
    if maxLines < 1 then maxLines = 1
    sz = sizes[sizes.Count() - 1]
    i = 0
    while i < sizes.Count()
        sz = sizes[i]
        ' ExtraBold advance is about 0.62em, so this many characters fit per line.
        cpl = Int(w / (sz * 0.62))
        if cpl < 8 then cpl = 8
        ' The first size is the display size and is reserved for titles that fit on
        ' ONE line. Allowing it to wrap put "The Forbidden Kingdom" on two lines at
        ' 119px - a third size alongside the 80px wrapped titles, and tall enough to
        ' push the Play button into the row below it.
        allowed = maxLines
        if i = 0 then allowed = 1
        if Len(title) <= cpl * allowed then exit while
        i = i + 1
    end while
    font = PkgFont(face, sz)
    ' Box the label to the lines it will actually use. The old `sz * 2.35 + 16` was
    ' short of two lines at EVERY size on this ladder (two lines of NotoSans ExtraBold
    ' run about 1.4em each), so the Label had nowhere to put line two and ellipsized
    ' line one instead - the font shrank and the title still read "The Lord of the
    ' Rings: The ...". Sizing from the real line count also keeps a one-line title
    ' tight, so the facts row below does not float away from it.
    cpl = Int(w / (sz * 0.62))
    if cpl < 8 then cpl = 8
    lines = 1
    if Len(title) > cpl and maxLines > 1 then lines = 2
    lineH = Int(sz * 1.4 + 0.5)
    h = lines * lineH + (lines - 1) * 6 + 8
    j = 0
    while j < nodes.Count()
        n = nodes[j]
        if n <> invalid
            ApplyFont(n, font)
            n.wrap = (maxLines > 1)
            n.maxLines = maxLines
            n.lineSpacing = 6
            n.width = w
            n.height = h
            n.ellipsizeOnBoundary = true
            n.text = title
        end if
        j = j + 1
    end while
    ' Hand the exact box height back: the callers position the facts row under it,
    ' and measuring with boundingRect() instead meant guessing (and clamping, which
    ' is what jammed the facts row into a two-line title).
    return h
end function

' An English subtitle track. Servers are inconsistent about this - some set lang to
' "eng", some "en", some only put "English" in the label - so all three are checked.
' SDH and forced English variants count: they are still English.
function IsEnglishTrack(t as Object) as Boolean
    if t = invalid then return false
    lang = LCase(AsStr(t.lang))
    lang = lang.Trim()
    if lang = "eng" or lang = "en" or lang = "english" or lang = "en-us" or lang = "en-gb" then return true
    label = LCase(AsStr(t.label))
    if label <> "" and (label.Instr("english") >= 0 or label.Instr("eng") >= 0) then return true
    return false
end function

function DefaultServer() as String
    return "https://movies.example.com"
end function

function RegGet(key as String, defaultValue = "" as String) as String
    sec = CreateObject("roRegistrySection", "movinite")
    if sec.Exists(key) then return sec.Read(key)
    return defaultValue
end function

sub RegSet(key as String, value as String)
    sec = CreateObject("roRegistrySection", "movinite")
    sec.Write(key, value)
    sec.Flush()
end sub

sub RegClear(key as String)
    sec = CreateObject("roRegistrySection", "movinite")
    if sec.Exists(key) then sec.Delete(key)
    sec.Flush()
end sub

function IsNonEmpty(v) as Boolean
    if v = invalid then return false
    if GetInterface(v, "ifString") <> invalid then return v.Trim() <> ""
    return true
end function

function FirstNonEmpty(a, b = invalid, c = invalid, d = invalid, e = invalid, f = invalid) as String
    if IsNonEmpty(a) then return a
    if IsNonEmpty(b) then return b
    if IsNonEmpty(c) then return c
    if IsNonEmpty(d) then return d
    if IsNonEmpty(e) then return e
    if IsNonEmpty(f) then return f
    return ""
end function

function AsStr(v) as String
    if v = invalid then return ""
    if GetInterface(v, "ifString") <> invalid then return v
    if GetInterface(v, "ifToStr") <> invalid then return v.ToStr()
    return "" + v
end function

function AsInt(v, defaultValue = 0 as Integer) as Integer
    if v = invalid then return defaultValue
    if GetInterface(v, "ifInt") <> invalid then return v
    if GetInterface(v, "ifFloat") <> invalid then return Int(v)
    s = AsStr(v).Trim()
    if s = "" then return defaultValue
    return s.ToInt()
end function

function FormatCount(n as Integer) as String
    if n < 0 then n = 0
    s = n.ToStr()
    out = ""
    while s.Len() > 3
        out = "," + s.Right(3) + out
        s = s.Left(s.Len() - 3)
    end while
    return s + out
end function

function LibKindLabel(kind as String) as String
    k = LCase(AsStr(kind))
    if k = "movies" then return "Movies"
    if k = "tv" then return "TV"
    if k = "music" then return "Music"
    if k = "video" or k = "videos" then return "Videos"
    if k = "" then return "Library"
    ' Right() avoids Mid()'s index-base ambiguity: k.Mid(2) dropped a character and
    ' rendered "other" as "Oher".
    if Len(k) < 2 then return UCase(k)
    return UCase(k.Left(1)) + Right(k, Len(k) - 1)
end function

' Height in lines from a profile name ("720p" -> 720, "4k" -> 2160).
function ProfileHeight(name as String) as Integer
    n = LCase(AsStr(name))
    if n = "4k" or n = "2160p" then return 2160
    digits = ""
    i = 0
    while i < Len(n)
        c = n.Mid(i, 1)
        if c >= "0" and c <= "9"
            digits = digits + c
        else
            exit while
        end if
        i = i + 1
    end while
    if digits = "" then return 0
    return AsInt(digits)
end function

' Highest profile in a list. The server returns them DESCENDING, so code that took
' the last entry was reporting (and requesting) the worst quality. Currently unused -
' kept because that ordering trap bit three separate call sites.
function BestProfile(arr as Object) as String
    if type(arr) <> "roArray" or arr.Count() = 0 then return ""
    best = ""
    bestH = -1
    for each p in arr
        h = ProfileHeight(AsStr(p))
        if h > bestH
            bestH = h
            best = AsStr(p)
        end if
    end for
    return best
end function

function LibFallbackArt(kind as String) as String
    k = LCase(AsStr(kind))
    if k = "movies" or k = "movie" then return "pkg:/images/lib/movies.jpg"
    if k = "tv" or k = "shows" then return "pkg:/images/lib/tv.jpg"
    if k = "music" then return "pkg:/images/lib/music.jpg"
    if k = "other" or k = "video" or k = "videos" then return "pkg:/images/lib/other.jpg"
    return "pkg:/images/lib/default.jpg"
end function

function LibCountLabel(lib as Object) as String
    if lib = invalid then return ""
    kind = LCase(AsStr(lib.kind))
    n = AsInt(lib.film_count)
    if n <= 0 then n = AsInt(lib.item_count)
    if n <= 0 then return ""
    word = "titles"
    if kind = "movies" and AsInt(lib.film_count) > 0 then word = "films"
    if kind = "tv" then word = "episodes"
    if kind = "music" then word = "tracks"
    return FormatCount(n) + " " + word
end function

function AsFloat(v, defaultValue = 0.0 as Float) as Float
    if v = invalid then return defaultValue
    if GetInterface(v, "ifFloat") <> invalid then return v
    if GetInterface(v, "ifInt") <> invalid then return v * 1.0
    s = AsStr(v).Trim()
    if s = "" then return defaultValue
    return s.ToFloat()
end function

function UrlEncode(s as String) as String
    ' roUrlTransfer is MAIN|TASK-only and cannot be created on the render thread.
    ' Percent-encode RFC 3986 unreserved characters over UTF-8 bytes.
    ' Do not use FromAsciiString: it is not reliably UTF-8 on every firmware.
    ' Asc() is treated as a Unicode code point (Roku OS 8+), then encoded to UTF-8.
    if s = invalid or s = "" then return ""
    hex = "0123456789ABCDEF"
    out = ""
    i = 1
    n = Len(s)
    while i <= n
        cp = Asc(Mid(s, i, 1))
        bytes = Utf8Bytes(cp)
        for each b in bytes
            if (b >= 48 and b <= 57) or (b >= 65 and b <= 90) or (b >= 97 and b <= 122) or b = 45 or b = 46 or b = 95 or b = 126
                out = out + Chr(b)
            else
                hi = Int(b / 16)
                lo = b - (hi * 16)
                out = out + "%" + Mid(hex, hi + 1, 1) + Mid(hex, lo + 1, 1)
            end if
        end for
        i = i + 1
    end while
    return out
end function

function Utf8Bytes(cp as Integer) as Object
    b = []
    if cp < 0 then cp = 0
    if cp <= 127
        b.Push(cp)
    else if cp <= 2047
        b.Push(192 + Int(cp / 64))
        b.Push(128 + (cp mod 64))
    else if cp <= 65535
        b.Push(224 + Int(cp / 4096))
        b.Push(128 + (Int(cp / 64) mod 64))
        b.Push(128 + (cp mod 64))
    else
        if cp > 1114111 then cp = 1114111
        b.Push(240 + Int(cp / 262144))
        b.Push(128 + (Int(cp / 4096) mod 64))
        b.Push(128 + (Int(cp / 64) mod 64))
        b.Push(128 + (cp mod 64))
    end if
    return b
end function

function JoinUrl(base as String, path as String) as String
    b = base.Trim()
    while b.Right(1) = "/"
        b = b.Left(b.Len() - 1)
    end while
    if path = invalid or path = "" then return b
    if path.Left(4) = "http" then return path
    if path.Left(1) <> "/" then path = "/" + path
    return b + path
end function

function AuthQuery(token as String) as String
    if token = invalid or token = "" then return ""
    return "ms_session=" + UrlEncode(token) + "&embed_session=1"
end function

function AppendQuery(url as String, extra as String) as String
    if extra = invalid or extra = "" then return url
    if url.Instr("?") > 0 then return url + "&" + extra
    return url + "?" + extra
end function

' Artwork filename or already-built path -> signed URL.
function ThumbUrl(base as String, name as String, token as String) as String
    if not IsNonEmpty(name) then return ""
    n = name.Trim()
    if n.Left(4) = "http" then return AppendQuery(n, AuthQuery(token))
    if n.Left(5) = "/api/" then return AppendQuery(JoinUrl(base, n), AuthQuery(token))
    return AppendQuery(JoinUrl(base, "/api/thumb/" + n), AuthQuery(token))
end function

sub SetPosterUrls(n as Object, url as String)
    if n = invalid then return
    n.FHDPosterUrl = url
    n.fhdposterurl = url
    n.HDPosterUrl = url
    n.hdposterurl = url
    n.SDPosterUrl = url
end sub

function ItemPosterUrl(base as String, it as Object, token as String, landscape = false as Boolean) as String
    if it = invalid then return ""
    hash = CardPoster(it, landscape)
    url = ThumbUrl(base, hash, token)
    if url = "" and AsInt(it.id) > 0
        url = ThumbUrl(base, "/api/items/" + AsStr(it.id) + "/poster-large", token)
    end if
    return url
end function

' 2.5.10 poster rules: series poster, then season poster, then a real poster, then the still.
function SeriesPoster(item as Object) as String
    if item = invalid then return ""
    if IsNonEmpty(item.show_poster) then return item.show_poster
    if IsNonEmpty(item.season_poster) then return item.season_poster
    if IsNonEmpty(item.poster) and item.poster <> item.thumb then return item.poster
    return FirstNonEmpty(item.thumb, item.poster)
end function

function SeriesPosterOnly(item as Object) as String
    if item = invalid then return ""
    if IsNonEmpty(item.show_poster) then return item.show_poster
    if IsNonEmpty(item.season_poster) then return item.season_poster
    if IsNonEmpty(item.poster) and item.poster <> item.thumb then return item.poster
    return ""
end function

function NestedPoster(item as Object) as String
    if item = invalid then return ""
    if type(item.tmdb) = "roAssociativeArray"
        return FirstNonEmpty(item.tmdb.poster, item.tmdb.show_poster, item.tmdb.season_poster)
    end if
    return ""
end function

function CardPoster(item as Object, landscape = false as Boolean) as String
    if item = invalid then return ""
    kind = AsStr(item.kind)
    ' Series poster, then season poster, then a real poster, then the still.
    series = FirstNonEmpty(item.show_poster, item.series_poster, item.season_poster)
    nested = NestedPoster(item)
    if landscape or kind = "video" or (not IsNonEmpty(item.poster) and AsStr(item.media_type) = "video" and kind <> "movie" and kind <> "episode")
        return FirstNonEmpty(item.thumb, item.poster, series, nested)
    end if
    if kind = "episode"
        return FirstNonEmpty(series, SeriesPoster(item), item.poster, item.poster_large, item.thumb, nested)
    end if
    return FirstNonEmpty(item.poster, item.poster_large, series, item.thumb, nested)
end function

function ItemTitle(item as Object) as String
    if item = invalid then return ""
    if AsStr(item.kind) = "show" then return FirstNonEmpty(item.display_name, item.show, item.title)
    if AsStr(item.kind) = "episode" then return FirstNonEmpty(item.show_title, item.show, item.title)
    if IsNonEmpty(item.show) and not IsNonEmpty(item.id) then return FirstNonEmpty(item.display_name, item.show)
    return FirstNonEmpty(item.title, item.show, item.album)
end function

function EpCode(item as Object) as String
    if item = invalid then return ""
    if AsStr(item.kind) <> "episode" then return ""
    s = AsInt(item.season)
    e = AsInt(item.episode)
    if s = 0 and e = 0 then return ""
    return "S" + Pad2(s) + "E" + Pad2(e)
end function

function Pad2(n as Integer) as String
    if n < 10 then return "0" + n.ToStr()
    return n.ToStr()
end function

function ItemSubtitle(item as Object, resume = false as Boolean) as String
    if item = invalid then return ""
    if resume and AsFloat(item.duration) > 0 and AsFloat(item.position) > 0 then
        left = Int((AsFloat(item.duration) - AsFloat(item.position)) / 60.0 + 0.5)
        if left < 1 then left = 1
        bit = EpCode(item)
        if bit <> "" then return bit + " - " + left.ToStr() + " min left"
        return left.ToStr() + " min left"
    end if
    if AsStr(item.kind) = "episode" then
        return FirstNonEmpty(EpCode(item), AsStr(item.year))
    end if
    return AsStr(item.year)
end function

function RuntimeLabel(item as Object) as String
    if item = invalid then return ""
    minutes = AsInt(item.runtime)
    if minutes <= 0 and AsFloat(item.duration) > 0
        minutes = Int(AsFloat(item.duration) / 60.0 + 0.5)
    end if
    if minutes <= 0 then return ""
    h = minutes \ 60
    remain = minutes - (h * 60)
    if h > 0 and remain > 0 then return h.ToStr() + " hr " + remain.ToStr() + " min"
    if h > 0 then return h.ToStr() + " hr"
    return minutes.ToStr() + " min"
end function

function RatingLabel(item as Object) as String
    if item = invalid then return ""
    r = AsFloat(item.rating)
    if r <= 0 then return ""
    n = Int(r * 10.0 + 0.5)
    return "★ " + (n \ 10).ToStr() + "." + (n mod 10).ToStr()
end function

function GenreLabel(item as Object) as String
    if item = invalid then return ""
    g = item.genres
    if type(g) = "roArray"
        bits = []
        i = 0
        while i < g.Count() and bits.Count() < 3
            s = AsStr(g[i])
            if s <> "" then bits.Push(s)
            i = i + 1
        end while
        return JoinSep(bits, ", ")
    end if
    return FirstNonEmpty(g, "")
end function

function JoinSep(bits as Object, sep as String) as String
    if bits = invalid or bits.Count() = 0 then return ""
    s = bits[0]
    i = 1
    while i < bits.Count()
        s = s + sep + bits[i]
        i = i + 1
    end while
    return s
end function

' Android TV hero facts: year · SxxExx · 2 hr 7 min · Drama, Crime · PG-13 · ★ 7.4
function ItemFacts(item as Object) as String
    if item = invalid then return ""
    bits = []
    if IsNonEmpty(item.year) then bits.Push(AsStr(item.year))
    code = EpCode(item)
    if code <> "" then bits.Push(code)
    rt = RuntimeLabel(item)
    if rt <> "" then bits.Push(rt)
    genres = GenreLabel(item)
    if genres <> "" then bits.Push(genres)
    if IsNonEmpty(item.certification) then bits.Push(item.certification)
    rate = RatingLabel(item)
    if rate <> "" then bits.Push(rate)
    return JoinSep(bits, "  ·  ")
end function

function ItemOverview(item as Object) as String
    if item = invalid then return ""
    if IsNonEmpty(item.overview) then return item.overview
    t = item.tmdb
    if type(t) = "roAssociativeArray" and IsNonEmpty(t.overview) then return t.overview
    return ""
end function

function ItemBackdrop(item as Object) as String
    if item = invalid then return ""
    hash = HeroBackdrop(item)
    if hash <> "" then return hash
    ' Details may still want a poster if there is no fanart.
    return FirstNonEmpty(item.poster, item.poster_large)
end function

' Wide fanart only. Do not fall back to a still or a portrait poster
' (those look low-res and cropped when used as a 1920-wide hero).
function HeroBackdrop(item as Object) as String
    if item = invalid then return ""
    nested = ""
    if type(item.tmdb) = "roAssociativeArray"
        nested = FirstNonEmpty(item.tmdb.backdrop, item.tmdb.show_backdrop, item.tmdb.fanart)
    end if
    return FirstNonEmpty(item.backdrop, item.show_backdrop, item.fanart, nested)
end function

function HeroBackdropUrl(item as Object) as String
    hash = HeroBackdrop(item)
    if hash = "" then return ""
    return ThumbUrl(m.global.serverUrl, hash, m.global.session)
end function

function ProgressPct(item as Object) as Float
    if item = invalid then return 0.0
    d = AsFloat(item.duration)
    p = AsFloat(item.position)
    if d <= 0 or p <= 0 then return 0.0
    pct = 100.0 * p / d
    if pct > 100 then return 100.0
    return pct
end function

function FormatClock(seconds as Float) as String
    if seconds < 0 then seconds = 0
    s = Int(seconds + 0.5)
    h = s \ 3600
    m = (s mod 3600) \ 60
    sec = s mod 60
    if h > 0 then return h.ToStr() + ":" + Pad2(m) + ":" + Pad2(sec)
    return m.ToStr() + ":" + Pad2(sec)
end function

function FileExt(path as String) as String
    if path = invalid then return ""
    p = path
    ' item paths are often just the filename or a full path; use the last dot
    i = 1
    last = 0
    while i <= p.Len()
        if p.Mid(i, 1) = "." then last = i
        i = i + 1
    end while
    if last < 1 then return ""
    return LCase(p.Mid(last))
end function

function AaStr(aa as Object, key as String, defaultValue = "" as String) as String
    if type(aa) <> "roAssociativeArray" then return defaultValue
    v = invalid
    if FindMemberFunction(aa, "Lookup") <> invalid then
        v = aa.Lookup(key)
    else
        v = aa[key]
    end if
    if IsNonEmpty(v) then return AsStr(v)
    return defaultValue
end function

function UrlHost(url as String) as String
    if url = invalid then return ""
    s = url
    i = s.Instr("://")
    if i > 0 then s = s.Mid(i + 3)
    c = s.Instr(":")
    sl = s.Instr("/")
    cut = 0
    if c > 0 and (sl = 0 or c < sl) then
        cut = c
    else
        cut = sl
    end if
    if cut > 0 then s = s.Left(cut - 1)
    return s
end function

function JsonSessionToken(j as Object) as String
    if type(j) <> "roAssociativeArray" then return ""
    keys = ["token", "session", "ms_session"]
    i = 0
    while i < keys.Count()
        v = AaStr(j, keys[i], "")
        if v <> "" then return v
        i = i + 1
    end while
    return ""
end function

function CookieJarValue(cookies as Object, name as String) as String
    if cookies = invalid then return ""
    if type(cookies) <> "roArray" then return ""
    want = LCase(name)
    for each c in cookies
        if type(c) = "roAssociativeArray"
            n = ""
            v = ""
            for each k in c
                lk = LCase(k)
                if lk = "name" then n = AsStr(c[k])
                if lk = "value" then v = AsStr(c[k])
            end for
            if LCase(n) = want and v <> "" then return v
        end if
    end for
    return ""
end function

function CookiesFromTransfer(xfer as Object, url as String, name as String) as String
    if xfer = invalid then return ""
    if FindMemberFunction(xfer, "GetCookies") = invalid then return ""
    host = UrlHost(url)
    tries = []
    tries.Push([host, "/"])
    tries.Push(["", "/"])
    if host <> "" then tries.Push(["." + host, "/"])
    i = 0
    while i < tries.Count()
        pair = tries[i]
        cookies = invalid
        cookies = xfer.GetCookies(pair[0], pair[1])
        val = CookieJarValue(cookies, name)
        if val <> "" then return val
        i = i + 1
    end while
    return ""
end function

function ParseSetCookie(headers as Object, name as String) as String
    if headers = invalid then return ""
    prefix = name + "="
    ' roUrlEvent can give an array of {header: value}, {Set-Cookie: ...}, or a single AA.
    ' Scan every value; some firmware omits the Set-Cookie name or uses another case.
    if type(headers) = "roArray"
        for each row in headers
            if type(row) = "roAssociativeArray"
                for each k in row
                    val = CookieValue(row[k], prefix)
                    if val <> "" then return val
                end for
            else if GetInterface(row, "ifString") <> invalid
                val = CookieValue(row, prefix)
                if val <> "" then return val
            end if
        end for
    else if type(headers) = "roAssociativeArray"
        for each k in headers
            val = CookieValue(headers[k], prefix)
            if val <> "" then return val
        end for
    else if GetInterface(headers, "ifString") <> invalid
        return CookieValue(headers, prefix)
    end if
    return ""
end function

function CookieValue(header as Dynamic, prefix as String) as String
    if header = invalid then return ""
    if type(header) = "roArray"
        for each part in header
            val = CookieValue(part, prefix)
            if val <> "" then return val
        end for
        return ""
    end if
    if GetInterface(header, "ifString") = invalid then return ""
    ' may be multiple cookies joined; find name=
    low = LCase(header)
    needle = LCase(prefix)
    idx = low.Instr(needle)
    if idx = 0 then return ""
    ' reject a match that is only a suffix of a longer cookie name
    if idx > 1
        prev = low.Mid(idx - 1, 1)
        if prev <> " " and prev <> "," and prev <> ";" and prev <> ":" then return ""
    end if
    rest = header.Mid(idx + prefix.Len())
    cut = rest.Instr(";")
    if cut > 0 then rest = rest.Left(cut - 1)
    return rest.Trim()
end function

function SessionTokenFrom(json as Object, headers as Object, xfer as Object, url as String) as String
    tok = JsonSessionToken(json)
    if tok <> "" then return tok
    tok = CookiesFromTransfer(xfer, url, "ms_session")
    if tok <> "" then return tok
    return ParseSetCookie(headers, "ms_session")
end function

function UserAgent() as String
    di = CreateObject("roDeviceInfo")
    model = di.GetModel()
    ver = ""
    if FindMemberFunction(di, "GetOSVersion") <> invalid
        os = di.GetOSVersion()
        if type(os) = "roAssociativeArray"
            ver = FirstNonEmpty(os.version, AsStr(os.major) + "." + AsStr(os.minor))
        else
            ver = AsStr(os)
        end if
    end if
    return "Movinite-Roku/" + AppVersion() + " (Roku " + AsStr(model) + "; " + ver + ")"
end function


function SceneOf(node as Object) as Object
    if node = invalid then return invalid
    if FindMemberFunction(node, "GetScene") <> invalid then return node.GetScene()
    return invalid
end function

sub Nav(node as Object, cmd as Object)
    sc = SceneOf(node)
    if sc <> invalid then sc.navCommand = cmd
end sub

sub Api(node as Object, cmd as Object)
    sc = SceneOf(node)
    if sc <> invalid then sc.apiCommand = cmd
end sub

sub Toast(node as Object, text as String)
    sc = SceneOf(node)
    if sc <> invalid then sc.toastText = text
end sub

sub Busy(node as Object, text as String)
    sc = SceneOf(node)
    if sc <> invalid then sc.busyText = text
end sub

sub BusyOff(node as Object)
    sc = SceneOf(node)
    if sc <> invalid then sc.busyText = "-"
end sub
