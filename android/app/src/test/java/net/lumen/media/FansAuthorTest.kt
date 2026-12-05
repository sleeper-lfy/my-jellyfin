package net.lumen.media

import android.graphics.Bitmap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okio.Buffer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33], qualifiers = "w393dp-h852dp-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class FansAuthorTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    private fun folder(key: String, parent: String, name: String, count: Int) =
        JSONObject().put("id", key).put("parent_id", parent).put("name", name).put("count", count)

    private fun file(id: Int, name: String, location: String) = JSONObject().put("id", id).put("name", name)
        .put("filename", "$name.mp4").put("folder_id", location).put("duration", 60).put("position", 2)
        .put("thumbnail", "/api/files/$id/thumbnail?frame=1")

    private fun author() = JSONObject().put("id", 9).put("creator", "林野影像").put("kind", "fans")
        .put("fans_folders", JSONArray(listOf(folder("travel", "", "旅行", 2),
            folder("jp", "travel", "日本", 2), folder("kyoto", "jp", "京都", 1), folder("home", "", "日常", 1))))
        .put("files", JSONArray(listOf(file(12, "视频 10", "jp"), file(13, "视频 2", "kyoto"), file(14, "日常", "home"))))

    @Test fun indexHandlesDirectoryScopeNaturalOrderAndEarlierServers() {
        val catalog = FansAuthorCatalog(author())
        assertEquals(listOf("全部视频", "旅行", "日本", "京都"), catalog.ancestors("kyoto").map { it.name })
        assertEquals(listOf(13L, 12L), catalog.visible("jp", true, "视频", true).map { it.id })
        assertEquals(listOf(12L), catalog.visible("jp", false, "", false).map { it.id })
        assertEquals(listOf(13L), catalog.visible("", true, "京都", false).map { it.id })
        assertEquals(listOf(14L, 13L, 12L), catalog.visible("", false, "", false).map { it.id })
        val fallback = FansAuthorCatalog(author().apply {
            remove("fans_folders")
            val files = getJSONArray("files")
            repeat(files.length()) { files.getJSONObject(it).remove("thumbnail") }
        })
        assertEquals(3, fallback.visible("", true, "", false).size)
        assertEquals("/api/files/13/thumbnail", fallback.videos[1].thumbnail)
        assertEquals(listOf(1, 2, 3, 4, 1), listOf(fansColumns(320, 1f), fansColumns(393, 1f), fansColumns(700, 1f),
            fansColumns(1000, 1f), fansColumns(393, 1.5f)))
        assertEquals(9f / 16f, fansCoverRatio(10, 80))
        assertEquals(2.4f, fansCoverRatio(80, 10))
    }

    @Test fun folderSheetFiltersTheWallAndMixedCoversOpenTheExactVideo() {
        MockWebServer().use { server ->
            server.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse {
                    assertEquals("Bearer abcdefghijklmnopqrstuvwxyz123456", request.getHeader("Authorization"))
                    assertEquals("1", request.requestUrl?.queryParameter("frame"))
                    val portrait = request.requestUrl?.encodedPath == "/api/files/13/thumbnail"
                    val bytes = Buffer()
                    Bitmap.createBitmap(if (portrait) 180 else 320, if (portrait) 320 else 180, Bitmap.Config.ARGB_8888)
                        .apply { eraseColor(android.graphics.Color.BLUE) }.compress(Bitmap.CompressFormat.JPEG, 90, bytes.outputStream())
                    return MockResponse().addHeader("X-Lumen-Video-Modified-Date", "2026-12-04").setBody(bytes)
                }
            }
            server.start()
            val activity = compose.activity
            val render = MainActivity::class.java.getDeclaredMethod("renderDetail", JSONObject::class.java).apply { isAccessible = true }
            compose.runOnUiThread {
                activity.api = Api(Connection(server.url("/").toString(), "abcdefghijklmnopqrstuvwxyz123456"))
                activity.kind = "fans"
                render.invoke(activity, author())
            }
            compose.onNodeWithTag("fansOpenFolders").performClick()
            compose.onNodeWithTag("fansFolder:travel").performClick()
            compose.onNodeWithTag("fansFolder:jp").performClick()
            compose.onNodeWithTag("fansConfirmFolder").performClick()
            compose.onNodeWithTag("fansVideo:14").assertDoesNotExist()
            compose.waitUntil(8_000) { compose.onAllNodesWithText("2026-12-04").fetchSemanticsNodes().size == 2 }
            val tall = compose.onNodeWithTag("fansCover:13").getUnclippedBoundsInRoot()
            val wide = compose.onNodeWithTag("fansCover:12").getUnclippedBoundsInRoot()
            assertTrue(tall.bottom - tall.top > tall.right - tall.left && wide.right - wide.left > wide.bottom - wide.top)
            compose.onNodeWithTag("fansCover:13").performClick()
            compose.runOnIdle {
                val intent = shadowOf(activity).nextStartedActivity
                assertEquals(PlayerActivity::class.java.name, intent.component?.className)
                assertEquals(9L, intent.getLongExtra("work_id", 0))
                assertEquals(13L, intent.getLongExtra("file_id", 0))
                assertTrue(intent.getStringExtra("browse_path")!!.contains("kind=fans"))
            }
            compose.onNodeWithTag("fansDirectOnly").performClick()
            compose.onNodeWithTag("fansVideo:12").assertIsDisplayed()
            compose.onNodeWithTag("fansVideo:13").assertDoesNotExist()
            compose.onNodeWithTag("fansSearch").performTextInput("10")
            compose.runOnIdle { render.invoke(activity, author()) }
            compose.onNodeWithText("10").assertIsDisplayed()
            compose.onNodeWithTag("fansVideo:12").assertIsDisplayed()
            compose.onNodeWithTag("fansVideo:13").assertDoesNotExist()
        }
    }
}
