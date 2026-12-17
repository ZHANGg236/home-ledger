"""主流应用/会员品牌知识库。

只做两件事：
1. 识别品牌 → 费用类型；
2. 按品牌类型给出可编辑的「推测原因」，例如视频会员 → 追剧。
金额不在这里计算。
"""
from __future__ import annotations

import re
import unicodedata

# (品牌, 别名, 分类, 推测原因, 类型)
_BRANDS: list[tuple[str, tuple[str, ...], str, str, str]] = [
    # 餐饮连锁
    ("海底捞", ("海底捞", "haidilao"), "food", "吃火锅/聚餐", "food"),
    ("星巴克", ("星巴克", "starbucks"), "food", "喝咖啡", "food"),
    ("瑞幸咖啡", ("瑞幸咖啡", "瑞幸", "luckin"), "food", "喝咖啡", "food"),
    ("麦当劳", ("麦当劳", "mcdonald"), "food", "吃饭", "food"),
    ("肯德基", ("肯德基", "kfc"), "food", "吃饭", "food"),
    ("必胜客", ("必胜客", "pizza hut"), "food", "吃饭", "food"),
    ("西贝", ("西贝莜面村", "西贝"), "food", "吃饭", "food"),
    ("太二酸菜鱼", ("太二酸菜鱼", "太二"), "food", "吃饭", "food"),
    ("外婆家", ("外婆家",), "food", "吃饭", "food"),
    ("喜茶", ("喜茶", "heytea"), "food", "喝奶茶", "food"),
    ("奈雪的茶", ("奈雪的茶", "奈雪"), "food", "喝奶茶", "food"),
    ("蜜雪冰城", ("蜜雪冰城", "蜜雪"), "food", "喝奶茶", "food"),
    ("霸王茶姬", ("霸王茶姬",), "food", "喝奶茶", "food"),
    ("古茗", ("古茗",), "food", "喝奶茶", "food"),
    ("茶百道", ("茶百道",), "food", "喝奶茶", "food"),

    # 视频
    ("腾讯视频", ("腾讯视频", "qqlive"), "fun", "追剧/看视频", "video"),
    ("爱奇艺", ("爱奇艺", "iqiyi", "奇异果"), "fun", "追剧/看视频", "video"),
    ("优酷", ("优酷", "youku"), "fun", "追剧/看视频", "video"),
    ("芒果TV", ("芒果tv", "芒果视频"), "fun", "追剧/看综艺", "video"),
    ("哔哩哔哩", ("哔哩哔哩", "bilibili", "b站", "大会员"), "fun", "看视频/追番", "video"),
    ("搜狐视频", ("搜狐视频",), "fun", "追剧/看视频", "video"),
    ("咪咕视频", ("咪咕视频",), "fun", "看视频/体育", "video"),
    ("抖音", ("抖音会员", "抖音", "dou+"), "fun", "刷短视频/看直播", "video"),
    ("快手", ("快手会员", "快手"), "fun", "刷短视频/看直播", "video"),
    ("Netflix", ("netflix", "奈飞"), "fun", "追剧/看视频", "video"),
    ("Disney+", ("disney+", "disneyplus"), "fun", "追剧/看视频", "video"),
    ("YouTube Premium", ("youtube premium", "youtube会员"), "fun", "看视频", "video"),
    ("Apple TV+", ("apple tv+", "appletv+"), "fun", "追剧/看视频", "video"),

    # 音乐 / 音频
    ("网易云音乐", ("网易云音乐", "网易云", "cloudmusic"), "fun", "听音乐", "music"),
    ("QQ音乐", ("qq音乐",), "fun", "听音乐", "music"),
    ("酷狗音乐", ("酷狗音乐", "酷狗"), "fun", "听音乐", "music"),
    ("酷我音乐", ("酷我音乐", "酷我"), "fun", "听音乐", "music"),
    ("咪咕音乐", ("咪咕音乐",), "fun", "听音乐", "music"),
    ("Apple Music", ("apple music",), "fun", "听音乐", "music"),
    ("Spotify", ("spotify",), "fun", "听音乐", "music"),
    ("喜马拉雅", ("喜马拉雅", "ximalaya", "喜马拉雅fm"), "fun", "听书/听音频", "audio"),
    ("蜻蜓FM", ("蜻蜓fm", "蜻蜓"), "fun", "听书/听音频", "audio"),
    ("荔枝FM", ("荔枝fm",), "fun", "听书/听音频", "audio"),
    ("小宇宙", ("小宇宙app", "小宇宙播客"), "fun", "听播客", "audio"),
    ("番茄畅听", ("番茄畅听",), "fun", "听书/听音频", "audio"),
    ("懒人听书", ("懒人听书",), "fun", "听书/听音频", "audio"),

    # 阅读 / 知识
    ("微信读书", ("微信读书",), "education", "看书", "reading"),
    ("掌阅", ("掌阅", "ireader"), "education", "看书", "reading"),
    ("QQ阅读", ("qq阅读",), "education", "看书", "reading"),
    ("起点读书", ("起点读书", "起点中文网"), "education", "看小说", "reading"),
    ("番茄小说", ("番茄小说",), "education", "看小说", "reading"),
    ("Kindle Unlimited", ("kindle unlimited", "kindle会员"), "education", "看书", "reading"),
    ("知乎盐选", ("知乎盐选", "盐选会员"), "education", "看故事/学习", "reading"),
    ("樊登读书", ("樊登读书", "帆书"), "education", "听书/学习", "learning"),
    ("得到", ("得到app", "得到会员", "罗辑思维"), "education", "学习课程", "learning"),
    ("混沌学园", ("混沌学园", "混沌大学"), "education", "学习课程", "learning"),
    ("极客时间", ("极客时间",), "education", "学习课程", "learning"),
    ("Coursera", ("coursera",), "education", "学习课程", "learning"),
    ("Udemy", ("udemy",), "education", "学习课程", "learning"),
    ("多邻国", ("多邻国", "duolingo"), "education", "学外语", "learning"),
    ("百词斩", ("百词斩",), "education", "学外语", "learning"),
    ("流利说", ("流利说",), "education", "学外语", "learning"),

    # 云存储 / AI / 软件
    ("百度网盘", ("百度网盘", "百度云"), "digital", "备份文件", "cloud"),
    ("阿里云盘", ("阿里云盘",), "digital", "备份文件", "cloud"),
    ("夸克", ("夸克网盘", "夸克会员", "夸克"), "digital", "备份文件", "cloud"),
    ("腾讯微云", ("腾讯微云", "微云"), "digital", "备份文件", "cloud"),
    ("坚果云", ("坚果云",), "digital", "备份文件", "cloud"),
    ("iCloud", ("icloud", "apple one"), "digital", "备份文件", "cloud"),
    ("Google One", ("google one",), "digital", "备份文件", "cloud"),
    ("Dropbox", ("dropbox",), "digital", "备份文件", "cloud"),
    ("ChatGPT Plus", ("chatgpt plus", "chatgpt", "openai"), "digital", "使用 AI 工具", "ai"),
    ("Claude Pro", ("claude pro", "claude"), "digital", "使用 AI 工具", "ai"),
    ("Gemini Advanced", ("gemini advanced", "google gemini"), "digital", "使用 AI 工具", "ai"),
    ("文心一言", ("文心一言", "文心会员"), "digital", "使用 AI 工具", "ai"),
    ("通义千问", ("通义千问", "通义"), "digital", "使用 AI 工具", "ai"),
    ("Kimi", ("kimi会员", "kimi智能助手"), "digital", "使用 AI 工具", "ai"),
    ("豆包", ("豆包会员", "豆包app"), "digital", "使用 AI 工具", "ai"),
    ("即梦", ("即梦", "jimeng"), "digital", "AI 创作", "ai"),
    ("Midjourney", ("midjourney",), "digital", "AI 创作", "ai"),
    ("WPS", ("wps会员", "wps"), "digital", "办公/文档", "software"),
    ("Microsoft 365", ("microsoft 365", "office 365", "office365"), "digital", "办公/文档", "software"),
    ("Adobe", ("adobe", "creative cloud"), "digital", "创作/设计", "software"),
    ("剪映", ("剪映", "capcut"), "digital", "视频剪辑", "software"),
    ("Canva", ("canva",), "digital", "设计/创作", "software"),
    ("Notion", ("notion",), "digital", "笔记/协作", "software"),
    ("1Password", ("1password",), "digital", "密码管理", "software"),
    ("迅雷", ("迅雷会员", "迅雷"), "digital", "下载/加速", "software"),
    ("QQ超级会员", ("qq超级会员", "qq会员"), "digital", "会员服务", "software"),

    # 游戏 / 健身
    ("Steam", ("steam",), "fun", "玩游戏", "game"),
    ("PlayStation Plus", ("playstation plus", "ps plus", "psn"), "fun", "玩游戏", "game"),
    ("Xbox Game Pass", ("xbox game pass", "xgp"), "fun", "玩游戏", "game"),
    ("王者荣耀", ("王者荣耀",), "fun", "玩游戏", "game"),
    ("原神", ("原神",), "fun", "玩游戏", "game"),
    ("Keep", ("keep会员", "keep"), "fun", "健身", "fitness"),
    ("乐刻", ("乐刻",), "fun", "健身", "fitness"),
    ("超级猩猩", ("超级猩猩",), "fun", "健身", "fitness"),

    # 购物 / 外卖 / 出行会员
    ("山姆会员店", ("山姆会员店", "山姆会员", "山姆"), "shopping", "购物会员", "shopping"),
    ("盒马X会员", ("盒马x会员", "盒马会员", "盒马"), "shopping", "购物会员", "shopping"),
    ("京东PLUS", ("京东plus", "京东会员"), "shopping", "购物会员", "shopping"),
    ("淘宝88VIP", ("88vip", "淘宝88vip", "淘宝会员"), "shopping", "购物会员", "shopping"),
    ("拼多多省钱月卡", ("省钱月卡", "拼多多会员"), "shopping", "购物会员", "shopping"),
    ("Costco", ("costco", "开市客"), "shopping", "购物会员", "shopping"),
    ("美团外卖会员", ("美团外卖会员", "美团会员"), "food", "点外卖", "food"),
    ("饿了么会员", ("饿了么会员", "饿了么"), "food", "点外卖", "food"),
    ("滴滴会员", ("滴滴会员",), "transport", "出行", "transport"),
    ("高德打车会员", ("高德打车会员", "高德会员"), "transport", "出行", "transport"),
    ("哈啰会员", ("哈啰会员", "哈啰单车"), "transport", "出行", "transport"),

    # 通讯 / 健康
    ("中国移动", ("中国移动", "移动会员"), "telecom", "话费/流量", "telecom"),
    ("中国联通", ("中国联通", "联通会员"), "telecom", "话费/流量", "telecom"),
    ("中国电信", ("中国电信", "电信会员"), "telecom", "话费/流量", "telecom"),
    ("平安好医生", ("平安好医生",), "health", "健康服务", "health"),
    ("微医", ("微医",), "health", "健康服务", "health"),
]


def _norm(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").lower().strip()
    text = re.sub(r"[\s\u3000]+", "", text)
    text = re.sub(r"[（）()【】\[\]·•,，。.\-_/\\|]", "", text)
    return text


_INDEX = []
for _name, _aliases, _category, _reason, _kind in _BRANDS:
    for _alias in (_name, *_aliases):
        _INDEX.append((_norm(_alias), _name, _category, _reason, _kind, _alias))
_INDEX.sort(key=lambda item: len(item[0]), reverse=True)


def detect_brand(text: str | None) -> dict | None:
    """最长别名优先，避免「腾讯」误匹配「腾讯视频」。"""
    haystack = _norm(text)
    if not haystack:
        return None
    for alias_norm, name, category, reason, kind, alias in _INDEX:
        if alias_norm and alias_norm in haystack:
            return {
                "name": name,
                "alias": alias,
                "category": category,
                "reason": reason,
                "kind": kind,
            }
    return None


def all_brands() -> list[dict]:
    return [
        {"name": name, "aliases": list(aliases), "category": category, "reason": reason, "kind": kind}
        for name, aliases, category, reason, kind in _BRANDS
    ]
