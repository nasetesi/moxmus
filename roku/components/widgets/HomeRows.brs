function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    idx = m.top.rowItemFocused
    row = 0
    col = 0
    if type(idx) = "roArray" and idx.Count() >= 2
        row = idx[0]
        col = idx[1]
    end if
    if key = "up" and row = 0
        FocusLog("rows: escape up from row 0")
        m.top.escapeUp = true
        return true
    end if
    if key = "left" and col = 0
        FocusLog("rows: escape left from col 0")
        m.top.escapeLeft = true
        return true
    end if
    ' Everything else is the RowList's own business.
    return false
end function
