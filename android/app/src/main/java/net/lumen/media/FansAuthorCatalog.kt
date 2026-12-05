package net.lumen.media

import java.text.Normalizer
import java.util.Locale
import org.json.JSONObject

internal data class FansFolder(val id: String, val parent: String?, val name: String, val count: Int)

internal data class FansVideo(
    val id: Long,
    val title: String,
    val filename: String,
    val folder: String,
    val thumbnail: String,
    val duration: Double,
    val position: Double,
    val completed: Boolean,
) {
    val continuing: Boolean get() = position > 0 && !completed
    val progress: Float get() = if (completed) 1f else if (duration > 0) (position / duration).toFloat().coerceIn(0f, 1f) else 0f
}

internal class FansAuthorCatalog(work: JSONObject) {
    val id = work.optLong("id")
    val author = work.optString("creator").ifBlank { work.optString("title") }
    val cover = if (work.isNull("cover")) "" else work.optString("cover")
    val folders: Map<String, FansFolder>
    val videos: List<FansVideo>
    private val children: Map<String, List<FansFolder>>

    init {
        val files = work.optJSONArray("files")
        val root = FansFolder("", null, "全部视频", files?.length() ?: 0)
        val index = linkedMapOf("" to root)
        work.optJSONArray("fans_folders")?.let { rows ->
            for (i in 0 until rows.length()) {
                val row = rows.optJSONObject(i) ?: continue
                val key = row.optString("id")
                val parent = row.optString("parent_id")
                val name = row.optString("name")
                if (key.isNotEmpty() && key !in index && parent in index && name.isNotEmpty()) {
                    index[key] = FansFolder(key, parent, name, row.optInt("count").coerceAtLeast(0))
                }
            }
        }
        folders = index
        children = index.values.filter { it.parent != null }.groupBy { requireNotNull(it.parent) }
            .mapValues { (_, items) -> items.sortedWith { a, b -> naturalFansOrder(a.name, b.name) } }
        videos = if (files == null) emptyList() else (0 until files.length()).mapNotNull { i ->
            val file = files.optJSONObject(i) ?: return@mapNotNull null
            val id = file.optLong("id").takeIf { it > 0 } ?: return@mapNotNull null
            val filename = file.optString("filename").ifBlank { file.optString("name") }
            FansVideo(
                id, file.optString("name").ifBlank { filename.ifBlank { "视频 $id" } }, filename,
                file.optString("folder_id").takeIf { it in folders }.orEmpty(),
                file.optString("thumbnail").takeIf { it.startsWith("/api/files/$id/thumbnail") }
                    ?: "/api/files/$id/thumbnail",
                file.optDouble("duration", 0.0), file.optDouble("position", 0.0),
                file.optBoolean("completed") || file.optInt("completed") == 1,
            )
        }.distinctBy { it.id }
    }

    fun childrenOf(id: String): List<FansFolder> = children[id].orEmpty()

    fun ancestors(id: String): List<FansFolder> =
        generateSequence(folders[id] ?: folders.getValue("")) { it.parent?.let(folders::get) }.toList().asReversed()

    fun location(id: String): String = ancestors(id).drop(1).joinToString(" / ") { it.name }

    fun visible(folder: String, recursive: Boolean, query: String, byFilename: Boolean): List<FansVideo> {
        val included = mutableSetOf(folder)
        if (folder.isEmpty() || recursive) {
            val pending = ArrayDeque(listOf(folder))
            while (pending.isNotEmpty()) {
                for (child in childrenOf(pending.removeLast())) {
                    included.add(child.id)
                    pending.add(child.id)
                }
            }
        }
        val term = foldFansName(query.trim())
        val matching = videos.filter { video -> video.folder in included && (term.isEmpty() ||
            listOf(video.title, video.filename, location(video.folder)).any { term in foldFansName(it) }) }
        return if (byFilename) matching.sortedWith { a, b ->
            naturalFansOrder(a.filename, b.filename).takeUnless { it == 0 } ?: a.id.compareTo(b.id)
        } else matching.sortedByDescending { it.id }
    }
}

private val fansNameParts = Regex("[0-9]+|[^0-9]+")

private fun foldFansName(value: String): String = Normalizer.normalize(value, Normalizer.Form.NFKC).lowercase(Locale.ROOT)

private fun naturalFansOrder(first: String, second: String): Int {
    val left = fansNameParts.findAll(foldFansName(first)).map { it.value }.iterator()
    val right = fansNameParts.findAll(foldFansName(second)).map { it.value }.iterator()
    while (left.hasNext() && right.hasNext()) {
        val a = left.next()
        val b = right.next()
        val aNumber = a.first() in '0'..'9'
        val bNumber = b.first() in '0'..'9'
        val order = if (aNumber && bNumber) {
            val digitsA = a.trimStart('0')
            val digitsB = b.trimStart('0')
            digitsA.length.compareTo(digitsB.length).takeUnless { it == 0 } ?: digitsA.compareTo(digitsB)
        } else if (aNumber != bNumber) aNumber.compareTo(bNumber) else a.compareTo(b)
        if (order != 0) return order
    }
    return left.hasNext().compareTo(right.hasNext()).takeUnless { it == 0 } ?: first.compareTo(second)
}

internal fun fansCoverRatio(width: Int, height: Int): Float =
    if (width <= 0 || height <= 0) 16f / 9f else (width.toFloat() / height).coerceIn(9f / 16f, 2.4f)

internal fun fansColumns(width: Int, fontScale: Float): Int = when {
    width < 350 || fontScale >= 1.4f -> 1
    width >= 920 -> 4
    width >= 600 -> 3
    else -> 2
}
