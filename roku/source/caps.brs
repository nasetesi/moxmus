function DetectCaps() as Object
    di = CreateObject("roDeviceInfo")
    caps = {
        native: true,
        hevc: false,
        hevc10: false,
        av1: false,
        vp9: false,
        ac3: false,
        eac3: false,
        dts: false,
        truehd: false,
        hdr10: false,
        hlg: false,
        dv: false,
        mkv: false,
        disp: 1920,
        dec: 1920,
        maxh: 1080,
        acopy: false
    }

    w = 1920
    h = 1080
    if FindMemberFunction(di, "GetDisplaySize") <> invalid
        sz = di.GetDisplaySize()
        if type(sz) = "roAssociativeArray"
            if sz.w <> invalid then w = AsInt(sz.w, w)
            if sz.h <> invalid then h = AsInt(sz.h, h)
        end if
    end if
    ' GetDisplaySize() is the UI/graphics surface, which Roku often renders smaller
    ' than the panel can show: this 40" set reports a 1280x720 UI but
    ' GetVideoMode() = "1080p" and plays 1080p video fine. Video capability must come
    ' from the video mode, or the channel caps itself at the UI size and asks the
    ' server to transcode lower than necessary.
    '
    ' GetDisplayProperties() is deliberately NOT used for dimensions - it returns the
    ' physical panel size in CENTIMETRES (88 x 49 here), which is what made the
    ' channel advertise disp=88 / dec=88 and forced 360p CPU transcodes.
    if FindMemberFunction(di, "GetVideoMode") <> invalid
        vh = ModeHeight(AsStr(di.GetVideoMode()))
        if vh > h
            h = vh
            w = Int(vh * 16 / 9)
        end if
    end if
    if w < 480 or h < 360
        w = 1920
        h = 1080
    end if
    long = w
    if h > long then long = h
    caps.disp = long
    caps.maxh = h
    caps.dec = long

    caps.hevc = CanDecode(di, "hevc", "")
    caps.hevc10 = CanDecode(di, "hevc", "main10") or CanDecode(di, "hevc", "main10hdr")
    if not caps.hevc10 and caps.hevc then caps.hevc10 = true
    caps.av1 = CanDecode(di, "av1", "")
    caps.vp9 = CanDecode(di, "vp9", "")

    caps.ac3 = CanDecodeAudio(di, "ac3")
    caps.eac3 = CanDecodeAudio(di, "eac3")
    caps.dts = CanDecodeAudio(di, "dts") or CanDecodeAudio(di, "dca")
    caps.truehd = CanDecodeAudio(di, "truehd") or CanDecodeAudio(di, "mlp")
    caps.acopy = caps.ac3 or caps.eac3 or caps.dts or caps.truehd

    ' HDR: display / HDMI
    if FindMemberFunction(di, "GetHdrStatus") <> invalid
        st = di.GetHdrStatus()
        if type(st) = "roAssociativeArray"
            if st.hdr10 = true then caps.hdr10 = true
            if st.hlg = true then caps.hlg = true
            if st.dolbyVision = true or st.dv = true then caps.dv = true
        end if
    end if
    if FindMemberFunction(di, "GetDisplayProperties") <> invalid
        props = di.GetDisplayProperties()
        if type(props) = "roAssociativeArray"
            if props.hdr10 = true then caps.hdr10 = true
            if props.hlg = true then caps.hlg = true
            if props.dolbyVision = true then caps.dv = true
        end if
    end if
    ' Many 4K Roku TVs decode 2160p HEVC
    if caps.hevc and long >= 3800 then caps.dec = 3840
    if caps.dec < caps.disp then caps.dec = caps.disp
    return caps
end function

' "1080p" / "2160p" / "720p" / "1080i" -> the numeric height.
function ModeHeight(mode as String) as Integer
    m = LCase(AsStr(mode))
    if m = "" then return 0
    digits = ""
    i = 0
    while i < Len(m)
        c = m.Mid(i, 1)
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

function CanDecode(di as Object, codec as String, profile as String) as Boolean
    if FindMemberFunction(di, "CanDecodeVideo") = invalid then return false
    req = { Codec: codec }
    if profile <> "" then req.Profile = profile
    r = di.CanDecodeVideo(req)
    if type(r) = "roAssociativeArray"
        if AsStr(r.result) = "true" or AsStr(r.Result) = "true" then return true
        return false
    end if
    if type(r) = "Boolean" or type(r) = "roBoolean"
        if r = true then return true
    end if
    return false
end function

function CanDecodeAudio(di as Object, codec as String) as Boolean
    if FindMemberFunction(di, "CanDecodeAudio") = invalid then return false
    r = di.CanDecodeAudio({ Codec: codec })
    if type(r) = "roAssociativeArray"
        if AsStr(r.result) = "true" or AsStr(r.Result) = "true" then return true
        return false
    end if
    if type(r) = "Boolean" or type(r) = "roBoolean"
        if r = true then return true
    end if
    return false
end function

function CapsQueryFrom(caps as Object) as String
    if caps = invalid then return "native=1&mkv=0"
    parts = []
    parts.Push("native=1")
    parts.Push("mkv=0")
    parts.Push(Flag("hevc", caps.hevc))
    parts.Push(Flag("hevc10", caps.hevc10))
    parts.Push(Flag("av1", caps.av1))
    parts.Push(Flag("vp9", caps.vp9))
    parts.Push(Flag("ac3", caps.ac3))
    parts.Push(Flag("eac3", caps.eac3))
    parts.Push(Flag("dts", caps.dts))
    parts.Push(Flag("truehd", caps.truehd))
    parts.Push(Flag("hdr10", caps.hdr10))
    parts.Push(Flag("hlg", caps.hlg))
    parts.Push(Flag("dv", caps.dv))
    parts.Push(Flag("acopy", caps.acopy))
    parts.Push("disp=" + AsStr(AsInt(caps.disp, 1920)))
    parts.Push("dec=" + AsStr(AsInt(caps.dec, 1920)))
    parts.Push("maxh=" + AsStr(AsInt(caps.maxh, 1080)))
    q = parts[0]
    i = 1
    while i < parts.Count()
        q = q + "&" + parts[i]
        i = i + 1
    end while
    return q
end function

function Flag(name as String, on as Boolean) as String
    if on then return name + "=1"
    return name + "=0"
end function
