package net.lumen.media

import android.content.Context
import android.os.Bundle
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.staggeredgrid.LazyVerticalStaggeredGrid
import androidx.compose.foundation.lazy.staggeredgrid.StaggeredGridCells
import androidx.compose.foundation.lazy.staggeredgrid.items
import androidx.compose.foundation.lazy.staggeredgrid.rememberLazyStaggeredGridState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.util.Locale
import java.util.function.LongConsumer
import net.lumen.media.ui.components.AppIcons
import org.json.JSONObject

internal class FansAuthorHost(
    context: Context,
    api: Api,
    requests: ImageRequests,
    work: JSONObject,
    state: Bundle?,
    private val play: LongConsumer,
    private val actions: LongConsumer,
) {
    val view = ComposeView(context)
    val authorId = work.optLong("id")
    private val loader = DiscoveryImageLoader(context, api, requests)
    private var catalog by mutableStateOf(FansAuthorCatalog(work))
    private var folder by mutableStateOf(state?.getString("folder").orEmpty().takeIf { it in catalog.folders }.orEmpty())
    private var recursive by mutableStateOf(state?.getBoolean("recursive", true) ?: true)
    private var query by mutableStateOf(state?.getString("query").orEmpty())
    private var byFilename by mutableStateOf(state?.getBoolean("byFilename") ?: false)
    private var imagesActive by mutableStateOf(true)
    private var imageEpoch by mutableIntStateOf(0)
    private var filterVersion by mutableIntStateOf(0)
    private var firstIndex = state?.getInt("index") ?: 0
    private var firstOffset = state?.getInt("offset") ?: 0
    private val sizes = mutableStateMapOf<Long, Float>()

    init {
        view.id = R.id.fans_author_host
        view.setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnDetachedFromWindow)
        view.setContent { DiscoveryTheme(darkTheme = true) { Page() } }
    }

    fun update(work: JSONObject) {
        catalog = FansAuthorCatalog(work)
        if (folder !in catalog.folders) selectFolder("")
    }

    fun setActive(value: Boolean) {
        if (value && !imagesActive) imageEpoch++
        imagesActive = value
    }
    fun dispose() = view.disposeComposition()

    fun goUp(): Boolean {
        val parent = catalog.folders[folder]?.parent ?: return false
        selectFolder(parent)
        return true
    }

    fun save(): Bundle = Bundle().apply {
        putString("folder", folder)
        putString("query", query)
        putBoolean("recursive", recursive)
        putBoolean("byFilename", byFilename)
        putInt("index", firstIndex)
        putInt("offset", firstOffset)
    }

    private fun selectFolder(value: String) {
        if (value in catalog.folders && value != folder) {
            folder = value
            recursive = true
            filterVersion++
        }
    }

    @Composable
    private fun Page() {
        var picker by remember { mutableStateOf<String?>(null) }
        var sorting by remember { mutableStateOf(false) }
        val grid = rememberLazyStaggeredGridState(firstIndex, firstOffset)
        val files = remember(catalog, folder, recursive, query, byFilename) {
            catalog.visible(folder, recursive, query, byFilename)
        }
        LaunchedEffect(grid) {
            snapshotFlow { grid.firstVisibleItemIndex to grid.firstVisibleItemScrollOffset }.collect { (index, offset) ->
                firstIndex = index
                firstOffset = offset
            }
        }
        LaunchedEffect(filterVersion) { if (filterVersion > 0) grid.scrollToItem(0) }
        Surface(Modifier.fillMaxSize()) {
            BoxWithConstraints(Modifier.fillMaxSize()) {
                val columns = fansColumns(maxWidth.value.toInt(), LocalDensity.current.fontScale)
                Column(Modifier.fillMaxSize().testTag("fansAuthorPage")) {
                    Column(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        AuthorHeader(catalog, files.size)
                        if (catalog.folders.size > 1) {
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                FolderPath(catalog, folder, ::selectFolder, Modifier.weight(1f))
                                TextButton({ picker = folder }, Modifier.testTag("fansOpenFolders")) {
                                    Text(stringResource(R.string.fans_folders))
                                }
                            }
                            if (folder.isNotEmpty()) {
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    FilterChip(recursive, { if (!recursive) { recursive = true; filterVersion++ } },
                                        { Text(stringResource(R.string.fans_include_subfolders)) }, Modifier.testTag("fansRecursive"))
                                    FilterChip(!recursive, { if (recursive) { recursive = false; filterVersion++ } },
                                        { Text(stringResource(R.string.fans_current_folder_only)) }, Modifier.testTag("fansDirectOnly"))
                                }
                            }
                        }
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            OutlinedTextField(query, {
                                query = it
                                filterVersion++
                            }, Modifier.weight(1f).testTag("fansSearch"),
                                placeholder = { Text(stringResource(if (folder.isEmpty()) R.string.fans_search_author else R.string.fans_search_folder), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                                singleLine = true)
                            Box {
                                TextButton({ sorting = true }, Modifier.testTag("fansSort")) {
                                    if (columns == 1) Icon(AppIcons.Sort, stringResource(if (byFilename) R.string.fans_sort_filename else R.string.fans_sort_recent))
                                    else Text(stringResource(if (byFilename) R.string.fans_sort_filename else R.string.fans_sort_recent))
                                }
                                DropdownMenu(sorting, { sorting = false }) {
                                    listOf(R.string.fans_sort_recent, R.string.fans_sort_filename).forEachIndexed { index, label ->
                                        DropdownMenuItem({ Text(stringResource(label)) }, {
                                            sorting = false
                                            byFilename = index == 1
                                            filterVersion++
                                        })
                                    }
                                }
                            }
                        }
                    }
                    if (files.isEmpty()) {
                        Text(stringResource(if (query.isBlank()) R.string.fans_no_videos else R.string.fans_no_matching_videos),
                            Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        LazyVerticalStaggeredGrid(StaggeredGridCells.Fixed(columns), Modifier.weight(1f).testTag("fansVideoWall"),
                            state = grid, contentPadding = PaddingValues(start = 14.dp, end = 14.dp, bottom = 20.dp, top = 4.dp),
                            verticalItemSpacing = 14.dp, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            items(files, key = { it.id }) { file ->
                                FansVideoCard(file, catalog.location(file.folder), sizes[file.id] ?: fansCoverRatio(0, 0),
                                    { sizes[file.id] = it }, { play.accept(file.id) }, { actions.accept(file.id) })
                            }
                        }
                    }
                }
            }
        }
        picker?.let { selected ->
            FolderSheet(catalog, selected, { picker = it }, { picker = null }, {
                selectFolder(selected)
                picker = null
            })
        }
    }

    @Composable
    private fun AuthorHeader(catalog: FansAuthorCatalog, count: Int) {
        val art = thumbnail(catalog.cover)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.size(44.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant), contentAlignment = Alignment.Center) {
                if (art is PosterLoadState.Ready) Image(art.bitmap.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                else Text(catalog.author.take(1), color = MaterialTheme.colorScheme.primary)
            }
            Column(Modifier.weight(1f)) {
                Text(catalog.author, style = MaterialTheme.typography.titleLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(stringResource(R.string.fans_video_count, count), color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall)
            }
        }
    }

    @Composable
    private fun thumbnail(path: String): PosterLoadState {
        var image by remember(path) { mutableStateOf<PosterLoadState>(PosterLoadState.Loading) }
        DisposableEffect(path, imagesActive, imageEpoch) {
            val request = if (imagesActive && path.isNotBlank()) loader.load(path) { image = it } else null
            onDispose { request?.close() }
        }
        return image
    }

    @Composable
    private fun FansVideoCard(file: FansVideo, path: String, ratio: Float, onRatio: (Float) -> Unit,
                              play: () -> Unit, actions: () -> Unit) {
        val art = thumbnail(file.thumbnail)
        val bitmap = (art as? PosterLoadState.Ready)?.bitmap
        LaunchedEffect(bitmap) { if (bitmap != null) onRatio(fansCoverRatio(bitmap.width, bitmap.height)) }
        val description = stringResource(if (file.continuing) R.string.fans_resume_video else R.string.fans_play_video, file.title)
        Column(Modifier.testTag("fansVideo:${file.id}")) {
            Box(Modifier.fillMaxWidth().aspectRatio(ratio).clip(RoundedCornerShape(8.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant).testTag("fansCover:${file.id}").clickable(role = Role.Button, onClick = play)
                .semantics { contentDescription = description }) {
                if (bitmap != null) {
                    Image(bitmap.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                } else {
                    Column(Modifier.align(Alignment.Center), horizontalAlignment = Alignment.CenterHorizontally) {
                        Icon(AppIcons.Library, null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (art == PosterLoadState.Failed) Text(stringResource(R.string.fans_missing_thumbnail),
                            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                Row(Modifier.align(Alignment.BottomEnd).fillMaxWidth().padding(5.dp),
                    horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                    if (file.continuing) {
                        Surface(color = Color(0xDC101820), shape = RoundedCornerShape(4.dp)) {
                            Text(stringResource(R.string.fans_resume), Modifier.padding(horizontal = 4.dp, vertical = 2.dp),
                                maxLines = 1, color = Color.White, style = MaterialTheme.typography.labelSmall)
                        }
                        Spacer(Modifier.weight(1f))
                    }
                    if (file.duration > 0) {
                        Surface(color = Color(0xDC101820), shape = RoundedCornerShape(4.dp)) {
                            Text(fansTime(file.duration), Modifier.padding(horizontal = 4.dp, vertical = 2.dp),
                                color = Color.White, style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
                if (file.progress > 0f) {
                    Box(Modifier.align(Alignment.BottomStart).fillMaxWidth(file.progress).height(3.dp)
                        .background(MaterialTheme.colorScheme.primary))
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(file.title, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                IconButton(actions, Modifier.size(48.dp)) {
                    Icon(AppIcons.More, stringResource(R.string.fans_video_actions, file.title))
                }
            }
            Text(path.ifBlank { stringResource(R.string.fans_file_root) }, style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            (art as? PosterLoadState.Ready)?.modifiedDate?.takeIf { it.isNotBlank() }?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun FolderPath(catalog: FansAuthorCatalog, folder: String, select: (String) -> Unit, modifier: Modifier = Modifier) {
    val scroll = rememberScrollState()
    LaunchedEffect(folder, scroll.maxValue) { scroll.scrollTo(scroll.maxValue) }
    Row(modifier.horizontalScroll(scroll), verticalAlignment = Alignment.CenterVertically) {
        val path = catalog.ancestors(folder)
        path.forEachIndexed { index, item ->
            if (index > 0) Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, Modifier.size(14.dp))
            val label = if (item.id.isEmpty()) stringResource(R.string.fans_all_videos) else item.name
            if (index == path.lastIndex) {
                Text(label, Modifier.widthIn(max = 180.dp).padding(horizontal = 4.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
            } else {
                TextButton({ select(item.id) }, Modifier.widthIn(max = 160.dp), contentPadding = PaddingValues(horizontal = 4.dp)) {
                    Text(label, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FolderSheet(catalog: FansAuthorCatalog, selected: String, select: (String) -> Unit, close: () -> Unit, confirm: () -> Unit) {
    val folder = catalog.folders[selected] ?: catalog.folders.getValue("")
    val children = catalog.childrenOf(folder.id)
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(onDismissRequest = close, sheetState = sheet) {
        Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 16.dp).testTag("fansFolderSheet"),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.fans_folders), Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                IconButton(close) { Icon(Icons.Filled.Close, stringResource(R.string.fans_close_folders)) }
            }
            FolderPath(catalog, folder.id, select, Modifier.fillMaxWidth())
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 260.dp)) {
                items(children, key = { it.id }) { child ->
                    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button) { select(child.id) }
                        .padding(horizontal = 4.dp, vertical = 6.dp).testTag("fansFolder:${child.id}"),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(AppIcons.Library, null, Modifier.size(18.dp))
                        Text(child.name, Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text(stringResource(R.string.fans_video_count, child.count), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, Modifier.size(16.dp))
                    }
                }
                if (children.isEmpty()) item {
                    Text(stringResource(R.string.fans_no_folder_children), Modifier.padding(vertical = 12.dp),
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Button(confirm, Modifier.fillMaxWidth().testTag("fansConfirmFolder")) {
                Text(if (folder.id.isBlank()) stringResource(R.string.fans_all_videos)
                    else stringResource(R.string.fans_view_folder, folder.name, folder.count), maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

private fun fansTime(duration: Double): String {
    val seconds = duration.toInt().coerceAtLeast(0)
    return if (seconds >= 3600) String.format(Locale.ROOT, "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
    else String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60)
}
