' 1.0.38: photo libraries (server 2.11.0, /api/photos/*). Pure helpers, kept apart from the screens.
' Photos are only served through /api/photos/*; no response carries a location, and these helpers never ask for one.

' "YYYY-MM-DD" of a wall-clock timestamp (the server stores the camera's local time as if it were UTC).
' roDateTime keeps UTC internally; ToISOString() is the UTC form, so the device zone never shifts the date.
function PhotoYmd(t as Object) as String
    if t = invalid then return ""
    secs = AsInt(t, -1)
    if secs < 0 then return ""
    dt = CreateObject("roDateTime")
    dt.FromSeconds(secs)
    iso = dt.ToISOString()
    if Len(iso) < 10 then return ""
    return iso.Left(10)
end function


function PhotoMonthName(mo as Integer) as String
    names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    if mo < 1 or mo > 12 then return ""
    return names[mo - 1]
end function

' "Jul 4, 2019"
function PhotoDateLabel(t as Object) as String
    ymd = PhotoYmd(t)
    if ymd = "" then return "No date"
    y = ymd.Left(4)
    mo = AsInt(Mid(ymd, 5, 2))
    d = AsInt(Mid(ymd, 8, 2))
    return PhotoMonthName(mo).Left(3) + " " + AsStr(d) + ", " + y
end function

' "July 2019" from "2019-07"
function PhotoMonthLabel(k as String) as String
    if Len(k) < 7 then return k
    y = k.Left(4)
    mo = AsInt(Mid(k, 5, 2))
    return PhotoMonthName(mo) + " " + y
end function

' "Jul 2019" or "Jul 2019 - Aug 2020"
function PhotoRangeLabel(t0 as Object, t1 as Object) as String
    a = PhotoYmd(t0)
    if a = "" then return ""
    fa = PhotoMonthName(AsInt(Mid(a, 5, 2))).Left(3) + " " + a.Left(4)
    b = PhotoYmd(t1)
    if b = "" then return fa
    fb = PhotoMonthName(AsInt(Mid(b, 5, 2))).Left(3) + " " + b.Left(4)
    if fa = fb then return fa
    return fa + " - " + fb
end function

function PhotoPlural(n as Integer, word as String) as String
    if n = 1 then return "1 " + word
    return FormatCount(n) + " " + word + "s"
end function

' "12 photos · 3 clips"
function PhotoCountLabel(count as Integer, clips as Integer) as String
    stills = count - clips
    if stills < 0 then stills = 0
    s = PhotoPlural(stills, "photo")
    if clips > 0 then s = s + "  ·  " + PhotoPlural(clips, "clip")
    return s
end function

' m:ss / h:mm:ss
function PhotoDurLabel(sec as Object) as String
    s = AsInt(sec, 0)
    if s <= 0 then return ""
    h = Int(s / 3600)
    mi = Int((s mod 3600) / 60)
    se = s mod 60
    if h > 0 then return AsStr(h) + ":" + Pad2(mi) + ":" + Pad2(se)
    return AsStr(mi) + ":" + Pad2(se)
end function

' Path helpers for albums ("2019 Trip/Day 1")


' "All albums  >  2019 Trip  >  Day 1"
function PhotoCrumbs(path as String) as String
    s = "All albums"
    if path = "" then return s
    parts = path.Split("/")
    for each part in parts
        if part <> "" then s = s + "   >   " + part
    end for
    return s
end function

' An image URL for a photo path from the API ("/api/photos/item/5/thumb"), with the session.
function PhotoImageUrl(base as String, path as String, token as String) as String
    if not IsNonEmpty(path) then return ""
    return AppendQuery(JoinUrl(base, path), AuthQuery(token))
end function

' The big image: /tv (1920 px) on the TV.
function PhotoTvPath(it as Object) as String
    p = AsStr(it.preview)
    if p = "" then return ""
    if Right(p, 8) = "/preview" then return Left(p, Len(p) - 8) + "/tv"
    return p
end function

' Tiles for one albums response: sub-folders, then the photos that sit directly in this folder are added by the screen.
function PhotoAlbumTiles(data as Object) as Object
    tiles = []
    if type(data) <> "roAssociativeArray" then return tiles
    if type(data.albums) <> "roArray" then return tiles
    for each a in data.albums
        tiles.Push({
            tile: "album",
            name: AsStr(a.name),
            path: AsStr(a.path),
            sub1: PhotoCountLabel(AsInt(a.count), AsInt(a.clips)),
            sub2: PhotoRangeLabel(a.t0, a.t1),
            cover: AsStr(a.cover_thumb)
        })
    end for
    return tiles
end function

' Tiles for the timeline: one per month, newest first (server order), with a year heading on the first month of a year.
function PhotoMonthTiles(data as Object) as Object
    tiles = []
    if type(data) <> "roAssociativeArray" then return tiles
    if type(data.months) <> "roArray" then return tiles
    lastYear = -1
    for each mo in data.months
        y = AsInt(mo.year)
        head = ""
        if y <> lastYear then head = AsStr(y)
        lastYear = y
        tiles.Push({
            tile: "month",
            name: PhotoMonthLabel(AsStr(mo.month)),
            month: AsStr(mo.month),
            sub1: PhotoCountLabel(AsInt(mo.count), AsInt(mo.clips)),
            sub2: "",
            yearHead: head,
            cover: AsStr(mo.cover_thumb)
        })
    end for
    return tiles
end function

function PhotoItemTile(it as Object) as Object
    clip = AsStr(it.kind) = "clip"
    sub1 = PhotoDateLabel(it.taken_at)
    if clip
        d = PhotoDurLabel(it.duration)
        if d <> "" then sub1 = "Clip  " + d + "   " + sub1
    end if
    return { tile: "photo", name: "", sub1: PhotoDateLabel(it.taken_at), sub2: "", cover: AsStr(it.thumb), item: it, clip: clip }
end function

function IsPhotoLibrary(lib as Object) as Boolean
    if lib = invalid then return false
    return LCase(AsStr(lib.kind)) = "photos"
end function
