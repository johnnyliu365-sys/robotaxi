# Live Report Parser / Landmark Patch - 2026-05-17

## Report Pull

- Source: A-machine `/get_logs?tags=AUTO_REPORT,FAILED_ORDER,MANUAL_REPORT&limit=500`
- Latest report id: `43039`
- Summary: `PLACE_ALIAS_UNKNOWN=8`, `PARSER_MISPARSE=1`, `NOTIFICATION_TRUNCATED=161`, `INTEGRATED_SPLIT_ERROR=24`, `UNKNOWN=174`, `PARSER_MISSING_FIELD=132`

## Parser Changes Applied

- Added self-location ride request parsing: `我在/我人在/我我在 X 去/到 Y`.
- Added support for destination cue `要到`, `搭到`, `坐到`, `乘到`.
- Added targeted cleanup for `Ｍ醒吾科大` while preserving old valid pickup `Ｍ中山晶華酒店`.
- Added no-space fleet prefix cleanup for `G/Y/K/Ｙ` before Chinese POI names.
- Added high-frequency POI keywords and aliases: 科大, 郵局, 派出所, 海巡署, 高島屋, CLUB, 大葉高島屋, 醒吾科大, 夜花園, 金荷, 西門好聲音, 金城派出所, 國光派出所, 龜山民安郵局, 八里龍形郵局, ATT/WAVE variants, RUFF.

## Covered Report Examples

- `#42859` `Ｍ醒吾科大(地球儀右邊) / [D_TAG]中和`
- `#42792` `我人在淡金路三段195號 叫一部車帶我去尊爵 KTV .淡水北投子1之15號`
- `#42707` `我我在新店區中正路700巷 / 要到國父紀念館3號`
- `#41386` `我在萬華峨嵋街115號，去三峽區大同路188號`
- `#40838` `八里龍形郵局`
- `#40098` `dd night club`
- `#39288/#39285` `wave 夜店`
- `#15189` `三芝國中門口公車站 / 搭到淡水真理大學`

## Landmark / Coordinate Status

### Already Present On A-machine

- `wave 夜店` / `WAVE CLUB`: `25.03548, 121.566`
- `宏國青山` / `宏國青山社區`: `25.167818, 121.445561`
- `蘆竹海巡署`: `25.121974, 121.263822`

### Safe Alias To Add When A-machine Endpoint Recovers

These can reuse existing `WAVE CLUB` coordinate because they refer to the same ATT/Wave location:

- `Att Wave Taipei` -> `25.03548, 121.566`
- `ATT WAVE TAIPEI` -> `25.03548, 121.566`
- `ATT 4 FUN` -> `25.03548, 121.566`
- `ATT4FUN` -> `25.03548, 121.566`

### Needs Coordinate Verification Before Writing

Do not write these blindly. Current A-machine `/api/geocode` and `/add_landmark` calls timed out, so they need verified coordinates before upload:

- `大葉高島屋`
- `醒吾科大`
- `八里龍形郵局`
- `西門好聲音`
- `DD NIGHT CLUB` / `dd night club`
- `AI CLUB`
- `RUFF`
- `金城派出所`
- `國光派出所`
- `龜山民安郵局`
- `大都會廣場`
- `樟樹國小`
- `花博公園圓山`
- `三芝國中門口公車站`
- `夜花園`
- `金荷`

## Blocked / Skipped

- Notification-truncated reports were not converted into parser truth.
- Bare `新棟` / `舊棟` remain contextual and were not made global aliases.
- A-machine geocode and add_landmark calls timed out during this run, so only parser code was changed.