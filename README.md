# Epg translator ai mizouh1984

![Version](https://img.shields.io/badge/Version-1.1.7-blue?style=for-the-badge)
![Enigma2](https://img.shields.io/badge/Enigma2-Python2%20%7C%20Python3-green?style=for-the-badge)
![OpenATV](https://img.shields.io/badge/OpenATV-7.6%20Compatible-orange?style=for-the-badge)
![E2Store](https://img.shields.io/badge/E2Store-Supported-purple?style=for-the-badge)

بلوجن احترافي لأجهزة **Enigma2** لترجمة دليل البرامج الإلكترونية (**EPG**) بالذكاء الاصطناعي والترجمة التلقائية المجانية، مزوّد بـ **سكين Full HD (1920×1080)** يدعم **اللغة العربية (RTL)** وأكثر من **45 لغة رسمية عالمية** مع جلب البوسترات عالية الجودة وتفاصيل الأفلام والمسلسلات تلقائياً.

---

## المميزات الرئيسية (Key Features)

### 1. واجهة احترافية وتجربة عرض سلسة
- **سكين Full HD 1920×1080 احترافي**: واجهة عصرية تدعم اللغة العربية الأصلية (RTL) على جميع صور الإنيجما 2 (OpenATV, OpenPLi, EGAMI, Pure2, VTi, BlackHole...) مع عرض البوستر مباشرة.
- **شريط التنقل التلقائي + الضغط مرتين على OK / الضغط المطول (SecondInfoBar)**:
  - شريط الميني بار السفلي يعرض بوسترات الحدث الحالي والقادم (بوسترين وأكثر) مع العنوان والوصف المترجمين بخط متوسط واضح.
  - عند الضغط المطول على `OK` (أو مرتين في وضع `InfoBar`) تظهر نافذة المعلومات الكاملة مع بوسترات الحدث الحالي والقادم وتفاصيلها المترجمة بالعربية.

### 2. توافق ذكي مع OpenATV 7.6 ومنع تضارب السكينات (جديد في v1.1.7)
- **قراءة إعداد `okbutton_mode` تلقائياً**: يقرأ البلوجن إعداد `config.usage.okbutton_mode` في صور OpenATV تلقائياً؛ فإذا كان زر `OK` مخصصاً لفتح قائمة القنوات (Channel List) لا يتدخل البلوجن نهائياً في الضغطة القصيرة، ويمكنك فتح نافذة البوسترات عبر **الضغط المطول على OK (OK Long)** أو مزامنة الشريط السفلي تلقائياً عند ظهور الإنفوبار (`InfoBar`).
- **إخفاء الإنفوبار الأصلي تلقائياً (`Auto-Hide Native InfoBar`)**: يخفي شريط السكين الأصلي بسلاسة عند فتح نافذة البوسترات الكاملة، ثم يعيده فور الإغلاق لتفادي أي تداخل بصري على الشاشة.

### 3. دعم شامل لباقات قمر Eutelsat 16°E وجلب البوسترات من TMDB
- **تغطية شاملة لأشهر الباقات الأوروبية**:
  - **DigitAlb** (الألبانية)
  - **Total TV** (الصربية / البلقان)
  - **MAXtv Sat** (الكرواتية)
  - **Pink International** (الصربية)
  - **Antik Sat** (السلوفاكية / التشيكية)
  - **Freesat Romania** (الرومانية)
  - **Parabole Réunion** (الفرنسية - المحيط الهندي)
- **تنظيف ذكي للعناوين واستخراج الاسم الأصلي**:
  - إزالة الرموز والكلمات الزائدة تلقائياً (`[HD]`، `(2023)`، `Premiere`، `Premijera`، `Premiéra`، `Premieră`، `Inédit`، `Sezoni`/`Sezona`، `Repriza`...).
  - استخراج الاسم الأصلي تلقائياً من داخل وصف البرنامج (`Titulli origjinal:`، `Originalni naziv:`، `Izvorni naziv:`، `Pôvodný názov:`، `Titlu original:`، `Titre original:`).
- **بحث متعدد اللغات وحفظ محلي**: البحث في **TMDB**، جلب الاسم الإنجليزي الرسمي والعربي مع الملخص والتقييم، وحفظ البوسترات مباشرة في `/media/hdd/poster/` أو `/media/usb/poster/`.

### 4. الأداء والسرعة والعمل بدون مفاتيح
- **تخزين مؤقت ذكي SQLite (`epg_cache.db` + `MD5`)**: يحفظ الترجمات ونتائج TMDB محلياً لعرض فوري (`0ms`) وتقليل استهلاك API بنسبة تتجاوز `80%`.
- **ترجمة مجمعة (Batch JSON)**: يترجم 5 إلى 10 برامج قادمة للقناة في طلب واحد.
- **معالجة خلفية غير متزامنة (Async Threading)**: تنفيذ كافة طلبات الشبكة في خيوط مستقلة لمنع تجمد الجهاز أو ظهور رمز التحميل الدوار (Spinner).
- **العمل بدون مفتاح أو بمفاتيح AI / TMDB**:
  - وضع مجاني تلقائي يبحث عن البوسترات عبر **TMDB / IMDb / TVMaze / Wikipedia** مع ترجمة تلقائية للعناوين الأوروبية بدون الحاجة لأي مفتاح.
  - دعم مفاتيح **TMDB**, **Google Gemini**, **Groq Cloud**, **OpenAI**, **DeepSeek**, **OpenRouter**, و**Custom Endpoint**.

---

## دمج البوسترات والترجمة داخل أي سكين خارجي (Skin XML Widgets)

يوفر التحديث **v1.1.7** ملحقات سكين اختيارية (`MizouPoster.py`، `MizouEpgTrans.py`، `MizouPosterPixmap.py`) للقراءة المباشرة والسريعة من قاعدة الكاش المحلية `epg_cache.db` دون أي تعارض مع السكين الأصلي.

### مثال عملي للإضافة داخل ملف `skin.xml`:

```xml
<!-- عرض بوستر البرنامج الحالي -->
<widget source="session.Event_Now" render="MizouPosterPixmap" position="40,700" size="210,315" zPosition="3" alphatest="blend">
  <convert type="MizouPoster">Poster</convert>
</widget>

<!-- عرض العنوان والوصف المترجمين للبرنامج الحالي -->
<widget source="session.Event_Now" render="Label" position="270,710" size="980,260" font="Regular;26" transparent="1">
  <convert type="MizouEpgTrans">Full</convert>
</widget>
```

### القيم المدعومة في محوّلات السكين (Converter Arguments):
- **`MizouPoster`**:
  - `Poster` : جلب مسار صورة البوستر المحفوظ محلياً.
  - `OriginalTitle` : عرض العنوان الإنجليزي الأصلي للفيلم أو المسلسل.
  - `Rating` : عرض تقييم العمل من TMDB.
- **`MizouEpgTrans`**:
  - `Title` : العنوان المترجم فقط.
  - `Description` : الوصف/الملخص المترجم فقط.
  - `Full` : دمج العنوان والوصف المترجمين معاً.
- **دعم الحدث القادم (`Event_Next`)**: يمكنك عرض بوستر وترجمة البرنامج القادم في السكين بتغيير `source="session.Event_Now"` إلى `source="session.Event_Next"`.

---

## التثبيت على أجهزة Enigma2 عبر Telnet / SSH

### 1. التثبيت اليدوي لحزمة IPK (الإصدار 1.1.7):
قم بنقل ملف الحزمة إلى مجلد `/tmp` في الريسيفر ثم نفّذ الأمر التالي:

```sh
opkg install --force-reinstall --force-overwrite /tmp/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.1.7_all.ipk
```

### 2. التحديث المباشر:
- يمكنك التحديث مباشرة من داخل واجهة البلوجن أو عبر متجر **E2Store** على جهازك.

---

## طريقة إدخال مفاتيح الذكاء الاصطناعي ومفتاح TMDB

1. افتح البلوجن **Epg translator ai mizouh1984** من قائمة الإضافات (Plugins).
2. اضغط على **الزر الأزرق (المفاتيح والإعدادات)**.
3. اختر مزود الذكاء الاصطناعي وأدخل المفتاح ومفتاح TMDB عبر لوحة المفاتيح الافتراضية (**VirtualKeyBoard**).
4. أو أضف المفاتيح يدوياً داخل ملف الإعدادات على المسار التالي:
   ```text
   /etc/enigma2/epgtranslator_keys.txt
   ```

---

## سجل التحديثات (Changelog)

### الإصدار v1.1.7
- قراءة إعداد `config.usage.okbutton_mode` في OpenATV تلقائياً لمنع تعارض زر `OK` مع قائمة القنوات ودعم التشغيل بالضغط المطول (`OK Long`) أو المزامنة التلقائية مع ظهور الإنفوبار.
- تفعيل الإخفاء التلقائي للإنفوبار الأصلي للسكين عند فتح شاشة البوسترات الكاملة وإعادته عند الإغلاق.
- إضافة ملحقات السكين الاختيارية `MizouPoster` و `MizouEpgTrans` و `MizouPosterPixmap` للقراءة المباشرة من الكاش لأي سكين خارجي بدون تعارض.
