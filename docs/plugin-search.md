# 影片发现插件开发指南 · 类别与标签

适用于 Lumen 插件 API v1。开发前先确认目标站点提供的分类标识、标签查询参数和组合查询语义。完整记录结构、域名权限和请求预算见[插件开发文档](plugin-development.md)。

## 按需求选择接口

| 用户操作 | 声明和输入 | 插件应做什么 |
| --- | --- | --- |
| 按类别获取影片 | `discover`，读取 `input.category` | 获取该类列表。未传类别时使用站点默认列表 |
| 按名称在线搜索 | `search` + `name`，读取 `input.query` | 查询片名 |
| 只按标签在线搜索 | `search` + `tag`，此时 `input.query` 为 `""` | 用 `input.tag` 查询站点标签 |
| 名称与标签同时搜索 | `search` + `["name","tag"]` | 两个条件都要满足，不能静默丢弃一个 |
| 在已发现的资料中筛选类别或标签 | 宿主本地查询 | 类别来自刷新记录，标签来自影片记录的 `tags` 数组 |

**在线搜索不会传递发现页选中的类别。** `search_filters` 只能是由 `name`、`tag` 组成的非空数组，省略时默认仅支持名称。加入 `category` 会导致安装校验失败。若需求是“某个类别内查标签”，先按类别刷新，再在本地筛选标签，范围限已获取的记录。0.4.44 Preview 1的 PC 版本增加独立的「浏览栏目」入口。支持该扩展的插件可在指定在线类别内按名称、标签或演员组合检索。

### 类别如何传入

1. 在「设置 → 第三方插件 → 分类路径」填入站点实际支持的值，例如 `films,series`。插件说明应列出有效标识、默认值和示例。
2. 常规刷新时，宿主按英文逗号拆分，去除首尾空白和空项，依次调用两次 `discover`，分别传入 `films` 和 `series`。留空时调用一次，省略 `input.category`。显式指定单个类别时只刷新该类。
3. 宿主为发现记录写入 `插件ID:类别`，未指定时使用 `插件ID:default`。插件返回稳定的站点记录 ID，勿将类别拼入 ID。同一作品在不同分类下应使用同一 ID。
4. `input.config.category` 是保存的整串配置。在线搜索时若站点要求固定分类，需明确约定默认范围或拒绝无法处理的多值配置。不要把整串配置当成单个分类标识。

### 标签如何传入

名称和标签各限 200 个字符，宿主去除首尾空白后至少一项非空。没有标签时省略 `input.tag`。标签是单个字符串，宿主不会按逗号拆成多个标签。返回的 `tags` 应来自站点实际数据，不能把用户输入直接填回影片记录。若只支持按名称搜索，即便能返回 `tags`，也只声明 `["name"]`。

## PC 在线栏目扩展（0.4.44 Preview 1）

不提供关键词也能浏览列表。API 版本保持 1，仍然使用 `discover`。在 manifest 顶层增加以下配置，旧插件可完全省略。下列值为接口示例，接入时只填写站点真实支持的选项。

```json
{
  "capabilities": ["discover"],
  "discovery": {
    "page_size": 30,
    "feeds": {"latest": "新收录", "popular": "下载量排行"},
    "categories": {"films": "电影", "series": "电视剧"},
    "filters": ["query", "tag", "actor"]
  }
}
```

- `feeds` 至少一个栏目。栏目与可选的 `categories` 均为站点标识到显示名的静态映射，每项最多 100 字符，每组最多 200 项。第一项为默认选项。栏目列表及分类由插件作者维护。
- `filters` 可省略。只声明可叠加的条件。名字字段用 `query`，演员用 `actor`，标签用 `tag`。条件均为不超过 200 字符的单个字符串，空值不传。不需要支持独立站点搜索也能提供栏目。
- 当 `input.operation === 'discover' && input.feed` 时，按栏目请求一页。没有 `feed` 时保留普通刷新行为，仍需支持分类留空。请求示例如下。

```json
{"operation":"discover","feed":"latest","category":"films","page":2,"page_size":30,"query":"北境","tag":"自然"}
```

- `page` 从 1 开始，最大 10000。按偏移量请求时使用 `(input.page - 1) * input.page_size`。每页大小在 1–100 之间，按稳定排序请求，建议用站点 ID 作为第二排序键。不要在 followups 中提前抓取下一页。
- 返回标准影片数组。返回的原始条数达到页大小才允许继续翻页。末尾空页保留上一页。单页合计超过声明值会报错。无数据返回空数组，访问错误应抛异常。
- 标识沿用来源 ID 和外部 ID。电影或 VR 同一类型内，明确的 `product_code` 和 `jav` 可按标准化番号关联。两个字段冲突时跳过。不要用标题猜测番号。命中本地文件时只关联结果，不自动更新已有资料。
- 推荐测试普通刷新、无关键词浏览、标签与分类组合、第二页、末尾空页、重复 ID、标识冲突、切换来源取消，以及未启用插件。运行 `python -m pytest tests/test_discovery_feed.py`。可对照 [Internet Archive 的说明](../plugins/internet-archive/README.md)和[代码](../plugins/internet-archive/plugin.js)。

## 最小示例

示例假设站点提供 GET 查询，返回 `{"items":[{"id":"42","title":"北境","url":"https://catalog.example.org/film/42","tags":["自然"]}]}`。域名为占位符。接入真实站点时替换域名、路径、参数和响应映射，确认站点将两个条件按交集处理。

`manifest.json`

```json
{
  "api_version": 1,
  "id": "catalog-search",
  "name": "分类与标签示例",
  "version": "1.0.0",
  "description": "分类刷新、片名与标签检索",
  "capabilities": ["discover", "search"],
  "search_filters": ["name", "tag"],
  "domains": ["catalog.example.org"],
  "base_url": "https://catalog.example.org"
}
```

`plugin.js`

```javascript
function buildRequest(input) {
    var base = input.config.base_url.replace(/\/$/, '');
    if (input.operation === 'discover') {
        var category = input.category || '';
        return {url: base + '/list' + (category ? '?category=' + encodeURIComponent(category) : '')};
    }
    if (input.operation !== 'search') throw new Error('不支持该操作');
    var name = (input.query || '').trim();
    var tag = (input.tag || '').trim();
    var params = [];
    if (name) params.push('title=' + encodeURIComponent(name));
    if (tag) params.push('subject=' + encodeURIComponent(tag));
    if (!params.length) throw new Error('请输入名称或标签');
    return {url: base + '/search?' + params.join('&')};
}

function parseResponse(input) {
    var items = JSON.parse(input.body).items;
    if (!Array.isArray(items)) throw new Error('站点响应缺少影片列表');
    return items.map(function (item) {
        if (item.id == null || !item.title || !item.url) throw new Error('影片缺少必要字段');
        return {id: String(item.id), title: item.title, url: item.url,
                kind: 'movie', tags: Array.isArray(item.tags) ? item.tags : []};
    });
}
```

解析器需要原始条件时，在请求对象上附带 `context`，再从 `parseResponse(input)` 的 `input.context` 读取。不要依赖全局变量跨调用保存状态。有效空列表返回 `[]`，登录页、验证页、格式异常或不支持的组合应明确报错。

## 可直接交给 Agent 的开发任务

> 为【站点名称及网址】开发 Lumen API v1 影片插件。阅读本页和 plugin-development.md，参考 plugins/internet-archive 的请求构造。先用站点公开文档或真实响应核实分类、名称、标签与组合查询能力，列明限制。交付 manifest.json、plugin.js、插件 README 和脱敏样例测试。说明分类标识、默认范围、安装方式、所需域名及验证方法。如果站点提供可分页的分类或榜单，使用 discovery 扩展实现栏目浏览并保留无 feed 时的刷新行为。只声明已验证的能力，不用最新列表替代搜索。禁止在代码、测试或文档中保存个人凭据。

验收时分别检查请求 URL、返回记录和发现页结果。

- [ ] 分类留空、单分类、双分类刷新，确认请求次数和本地分类归属。同一 ID 跨类别时检查重复记录。
- [ ] 仅名称、仅标签、名称加标签分别命中正确记录。用只符合一个条件的反例验证交集。
- [ ] 用中文、空格、`&`、`+` 验证 URL 编码。两个字段都空时不得发出搜索请求。
- [ ] 仅名称来源收到标签查询时宿主提示不支持。空结果与站点错误分开处理。
- [ ] 已入库作品命中时，确认本地资料、评分和播放进度未被覆盖。

参考[真实插件实现](../plugins/internet-archive/plugin.js)和[站点搜索测试](../tests/test_discovery_search.py)。宿主入口为 [Plugins.refresh](../src/lumen/plugins.py) 和 [search_sites](../src/lumen/discovery_search.py)。
