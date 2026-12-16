# Epg translator ai mizouh1984

بلوجن احترافي لأجهزة **Enigma2** لترجمة دليل البرامج الإلكترونية (**EPG**) بالذكاء الاصطناعي والترجمة التلقائية المجانية، مع **سكين Full HD (1920x1080)** يدعم **اللغة العربية (RTL)** وأكثر من **45 لغة رسمية عالمية**.

---

## المميزات الرئيسية (Key Features)

- **سكين Full HD 1920×1080 احترافي**: واجهة سلسة وعصرية تدعم اللغة العربية الأصلية على جميع صور الإنيجما 2 مع عرض البوستر مباشرة.
- **دعم شامل لباقات قمر Eutelsat 16°E وجلب البوسترات من TMDB**:
  - **DigitAlb** (الألبانية)، **Total TV** (الصربية/البلقان)، **MAXtv Sat** (الكرواتية)، **Pink International** (الصربية)، **Antik Sat** (السلوفاكية/التشيكية)، **Freesat Romania** (الرومانية)، و**Parabole Réunion** (الفرنسية - المحيط الهندي).
  - تنظيف العناوين من الرموز الزائدة (`[HD]`، `(2023)`، `Premiere`، `Premijera`، `Premiéra`، `Premieră`، `Inédit`، `Sezoni`/`Sezona`، `Repriza`...) واستخراج الاسم الأصلي تلقائياً من داخل الوصف (`Titulli origjinal:`، `Originalni naziv:`، `Izvorni naziv:`، `Pôvodný názov:`، `Titlu original:`، `Titre original:`).
  - البحث متعدد اللغات في TMDB، جلب الاسم الإنجليزي الرسمي والعربي مع الملخص الرسمي، وتحويل البوسترات إلى صيغة JPEG قياسية متوافقة مع `ePicLoad`.
- **تخزين البوسترات المشترك (Shared Poster Cache / Export Path)**:
  - تصدير نسخة قياسية من البوستر بصيغة `.jpg` تلقائياً في مسارات السكينات الشائعة (`/tmp/poster/` أو `/media/hdd/poster/` أو `xtraEvent/poster`) بأسماء `<event_id>.jpg` والاسم الأصلي والمنظف والإنجليزي لتظهر تلقائياً في سكينات **Fury** و**Metrix** و**Estuary** و**xtraEvent**.
- **أوضاع عرض البوسترات ومنع تضارب السكينات (Display Mode)**:
  - `Inside Plugin OSD`: عرض البوسترات داخل شريط الميني بار ونافذة `2x OK / OK Long` مع التصدير للسكين.
  - `Skin Feed / Background`: جلب وتصدير البوسترات والترجمة في الخلفية بصمت لكي يعرضها سكين الجهاز مباشرة بدون فتح نافذة البلوجن وبدون التدخل في زر OK.
  - `Disabled`: إيقاف جلب البوسترات تماماً مع استمرار ترجمة نصوص الـ EPG.
- **تخزين مؤقت ذكي SQLite (epg_cache.db + MD5)**: يحفظ الترجمات ونتائج TMDB محلياً لعرض فوري (0ms) وتقليل استهلاك API بنسبة تتجاوز 80%.
- **ترجمة مجمعة (Batch JSON)**: يترجم 5 إلى 10 برامج قادمة للقناة في طلب واحد.
- **معالجة خلفية غير متزامنة**: كافة طلبات الشبكة في خيوط مستقلة لمنع تجمد الجهاز أو ظهور رمز التحميل الدوار.
- **توافق كامل مع OpenATV 7.6 وOpenPLi وزر OK ومنع تضارب السكينات**:
  - يقرأ البلوجن إعداد الصورة تلقائياً بأمان تام على **OpenATV 7.6+** (`config.usage.ok_is_channelselection` و`ButtonSetup` و`/etc/enigma2/settings`) وعلى **OpenPLi** (`config.usage.okbutton_mode`): إذا كان زر OK مخصصاً لفتح قائمة القنوات لا يتدخل البلوجن نهائياً في دالة `toggleShow` ولا في الضغطة القصيرة، ويمكنك فتح نافذة البوسترات عبر **الضغط المطول على OK (OK Long)** أو زر **INFO** أو تلقائياً مع ظهور الإنفوبار (`InfoBar`).
  - **إخفاء الإنفوبار الأصلي تلقائياً (`Auto-Hide Native InfoBar`)**: يخفي شريط السكين الأصلي بسلاسة عند فتح نافذة البوسترات ثم يعيده عند الإغلاق لتفادي أي تداخل بصري على الشاشة.
- **ملحقات السكين (Converter / Renderer) للدمج المباشر في أي سكين خارجي بدون تعارض**:
  - `MizouPoster.py`: قراءة مسار البوستر (عبر `event_id` والاسم الإنجليزي) مباشرة من المسار المشترك و`epg_cache.db`.
  - `MizouEpgTrans.py`: قراءة العنوان والوصف المترجمين فوراً داخل أي سكين.
  - `MizouPosterPixmap.py`: عارض البوسترات المباشر `render="MizouPosterPixmap"`.
- **العمل بدون مفتاح أو بمفاتيح AI / TMDB**:
  - وضع مجاني تلقائي يبحث عن البوسترات عبر TMDB / IMDb / TVMaze / Wikipedia مع ترجمة تلقائية للعناوين الأوروبية بدون الحاجة لأي مفتاح.
  - دعم مفاتيح **TMDB**, **Google Gemini**, **Groq Cloud**, **OpenAI**, **DeepSeek**, **OpenRouter**, و**Custom Endpoint**.

---

## دمج البوسترات والترجمة داخل أي سكين خارجي (Skin XML Widgets)

```xml
<widget source="session.Event_Now" render="MizouPosterPixmap" position="40,700" size="210,315" zPosition="3" alphatest="blend">
  <convert type="MizouPoster">Poster</convert>
</widget>
<widget source="session.Event_Now" render="Label" position="270,710" size="980,260" font="Regular;26">
  <convert type="MizouEpgTrans">Full</convert>
</widget>
```

---

## التثبيت على أجهزة Enigma2 عبر Telnet / SSH

```sh
opkg install --force-reinstall --force-overwrite /tmp/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.1.9_all.ipk
```

---

## طريقة إدخال مفاتيح الذكاء الاصطناعي ومفتاح TMDB على الريسيفر

1. افتح البلوجن **Epg translator ai mizouh1984** من قائمة الإضافات.
2. اضغط على **الزر الأزرق (المفاتيح والإعدادات)**.
3. اختر مزود الذكاء الاصطناعي وأدخل المفتاح ومفتاح TMDB عبر **VirtualKeyBoard**، أو أضفها مباشرة في الملف: `/etc/enigma2/epgtranslator_keys.txt`.
