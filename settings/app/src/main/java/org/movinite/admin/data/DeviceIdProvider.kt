package org.movinite.admin.data

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri

/**
 * Lets the player app (same signing key) read this install's device_id so
 * POST /api/handoff/start uses the id that Settings will redeem with.
 */
class DeviceIdProvider : ContentProvider() {
    override fun onCreate(): Boolean = true

    override fun query(
        uri: Uri,
        projection: Array<out String>?,
        selection: String?,
        selectionArgs: Array<out String>?,
        sortOrder: String?,
    ): Cursor {
        val id = context?.let { DeviceIdStore.getOrCreate(it) } ?: ""
        val c = MatrixCursor(arrayOf(COLUMN))
        c.addRow(arrayOf(id))
        return c
    }

    override fun getType(uri: Uri): String = "vnd.android.cursor.item/vnd.movinite.device_id"
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = 0

    companion object {
        const val COLUMN = "device_id"
        const val PERMISSION = "org.movinite.admin.READ_DEVICE_ID"
    }
}
