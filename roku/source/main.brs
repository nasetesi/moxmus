sub Main(args as Dynamic)
    screen = CreateObject("roSGScreen")
    m.port = CreateObject("roMessagePort")
    screen.SetMessagePort(m.port)
    g = screen.GetGlobalNode()
    g.AddFields({
        serverUrl: "",
        publicUrl: "",
        session: "",
        username: "",
        capsQuery: "",
        caps: {},
        appVersion: "0.1.8",
        pendingCount: 0,
        debugFocus: true
    })
    scene = screen.CreateScene("MainScene")
    screen.Show()
    ' Kick the scene only after Show(). Tasks and Timers started in init()
    ' (during CreateScene) often never run, which leaves the splash up.
    if scene <> invalid
        scene.boot = true
        ApplyInput(scene, args)
    end if
    inputObj = CreateObject("roInput")
    inputObj.SetMessagePort(m.port)
    while true
        msg = wait(0, m.port)
        msgType = type(msg)
        if msgType = "roSGScreenEvent"
            if msg.IsScreenClosed() then return
        else if msgType = "roInputEvent"
            if msg.IsInput()
                ApplyInput(scene, msg.GetInfo())
            end if
        end if
    end while
end sub

' Launch args and roInputEvent both carry contentId + mediaType.
sub ApplyInput(scene as Object, info as Object)
    if scene = invalid or info = invalid then return
    if type(info) <> "roAssociativeArray" then return
    cid = ""
    mt = ""
    if info.contentId <> invalid then cid = AsStr(info.contentId)
    if cid = "" and info.contentid <> invalid then cid = AsStr(info.contentid)
    if info.mediaType <> invalid then mt = AsStr(info.mediaType)
    if mt = "" and info.mediatype <> invalid then mt = AsStr(info.mediatype)
    if cid = "" then return
    scene.inputArgs = { contentId: cid, mediaType: mt }
end sub
