# AHS-MediaDL

تطبيق سطح مكتب لتنزيل الفيديو والصوت وإدارة مهام التنزيل، مبني باستخدام **Rust وTauri v2** للخلفية و**Svelte 5 وTypeScript** للواجهة، ويستخدم **yt-dlp** لاستخراج الوسائط وتنزيلها و**FFmpeg** للدمج والتحويل عند الحاجة.

> هذا المستودع هو إصدار Rust/Tauri الحالي. لا يحتوي على بنية Python/PyQt6 القديمة.

## المميزات

- فحص روابط الوسائط وعرض البيانات والجودات والترجمات المتاحة.
- البحث في YouTube من داخل التطبيق.
- تنزيل فيديو أو صوت، وتنزيل قوائم التشغيل والروابط المتعددة.
- تحديد الجودة والصيغة المتاحة من المصدر، مع خيارات لاستخراج الصوت.
- تنزيل الترجمات ودمجها عندما تكون متاحة ومتوافقة.
- طابور تنزيلات مع حد للتنزيلات المتزامنة والإيقاف والاستئناف والإلغاء وإعادة المحاولة.
- سجل محلي للتنزيلات، مع السماح بتسجيل عمليات متعددة للرابط نفسه.
- إعدادات اللغة العربية والإنجليزية، والمظهر، ومجلد الحفظ، وحد السرعة، والكوكيز، والإشعارات.
- تحديث أدوات yt-dlp وFFmpeg من داخل التطبيق على المنصات التي تتوفر لها حزم مدعومة.
- مراقبة الحافظة، وإشعارات سطح المكتب، وأيقونة منطقة النظام حيث يدعمها النظام.

الجودات والصيغ الفعلية تعتمد على المصدر وعلى المسارات التي يعرضها yt-dlp؛ لا يضمن التطبيق توفر دقة أو صيغة بعينها لكل فيديو.

## التقنيات

| الجزء | التقنية |
|---|---|
| واجهة سطح المكتب | Tauri v2 |
| الواجهة | Svelte 5 + TypeScript |
| التنسيق | Tailwind CSS v4 |
| الخلفية | Rust (Edition 2024) |
| محرك الوسائط | yt-dlp |
| المعالجة والدمج | FFmpeg / FFprobe |
| سجل التنزيلات | SQLite عبر rusqlite |

## متطلبات التطوير

- Git.
- Node.js 22 LTS (22.12 أو أحدث) وnpm.
- Rust 1.85 أو أحدث (Edition 2024) مع Cargo؛ يُفضّل استخدام Rust stable.
- مكونات Rust `rustfmt` و`clippy` لتشغيل جميع فحوصات الجودة.
- متطلبات Tauri الأصلية الخاصة بنظام التشغيل، الموضحة أدناه.

### Fedora

```bash
sudo dnf install webkit2gtk4.1-devel openssl-devel curl wget file \
  libappindicator-gtk3-devel librsvg2-devel libxdo-devel
sudo dnf group install "c-development"
```

ثبّت Rust وCargo من rustup أو من حزم التوزيعة، وتأكد من توفر `rustc` و`cargo`. عند استخدام rustup:

```bash
rustup toolchain install stable
rustup component add rustfmt clippy
```

إذا كنت تستخدم حزم Fedora بدل rustup، ثبّت حزمتي `rustfmt` و`clippy` المتوافقتين مع إصدار Rust لديك من DNF.

### Ubuntu / Debian

```bash
sudo apt update
sudo apt install libwebkit2gtk-4.1-dev build-essential curl wget file \
  libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev
```

### Windows

ثبّت:

1. Node.js 22 LTS.
2. Rust stable مع هدف MSVC.
3. Visual Studio Build Tools مع workload **Desktop development with C++**.
4. Microsoft Edge WebView2 Runtime (غالبًا يكون مثبتًا على إصدارات Windows الحديثة).

### macOS

ثبّت Xcode Command Line Tools وNode.js 22 LTS وRust stable:

```bash
xcode-select --install
```

راجع متطلبات Tauri الرسمية وأسماء الحزم المحدثة قبل إعداد جهاز جديد: <https://v2.tauri.app/start/prerequisites/>.

## تشغيل المشروع من المصدر

نفّذ الأوامر التالية من **جذر المستودع**، أي المجلد الذي يحتوي على `package.json`:

```bash
git clone https://github.com/AHS-Official/AHS-MediaDL.git
cd AHS-MediaDL
npm ci
npm run tauri dev
```

يستدعي Tauri أمر `npm run dev` تلقائيًا في وضع التطوير. لا تحتاج إلى الانتقال إلى `src-tauri` لتشغيل أوامر Cargo؛ استخدم `--manifest-path` من جذر المشروع كما في قسم الفحوصات.

### بناء نسخة إنتاجية

```bash
npm run tauri build
```

تُحفظ ملفات البناء داخل مجلدات الإخراج التي ينشئها Tauri وCargo، وهي مستثناة من Git بواسطة `.gitignore`.

## بناء حزم التثبيت على Linux

إعداد Tauri الحالي مفعّل للتغليف (`bundle.active = true` و`targets = all`). من جذر المشروع يمكنك إنتاج الحزم المناسبة لنظام البناء:

### Fedora / RHEL-like — RPM وAppImage

تأكد من تثبيت متطلبات Tauri الخاصة بـFedora، ثم ثبّت أداة بناء RPM ونفّذ الأوامر التالية:

```bash
sudo dnf install rpm-build
npm ci
npm run bundle:linux:fedora
npm run verify:linux:fedora
```

تظهر النتائج في:

- `src-tauri/target/release/bundle/rpm/` — حزمة RPM للتثبيت والإدارة بواسطة DNF.
- `src-tauri/target/release/bundle/appimage/` — ملف AppImage قابل للتشغيل دون تثبيت تقليدي.

تثبيت حزمة RPM على Fedora:

```bash
sudo dnf install ./src-tauri/target/release/bundle/rpm/*.rpm
```

بعد التثبيت افتح AHS-MediaDL من قائمة التطبيقات. لإزالة الحزمة استخدم اسم الحزمة الذي يعرضه `rpm -qa | grep -i ahs-mediadl` مع `sudo dnf remove`.

تشغيل AppImage:

```bash
chmod +x src-tauri/target/release/bundle/appimage/*.AppImage
src-tauri/target/release/bundle/appimage/*.AppImage
```

### Ubuntu / Debian — DEB وAppImage

ثبّت متطلبات Tauri لـDebian/Ubuntu، ثم نفّذ:

```bash
npm ci
npm run bundle:linux:debian
npm run verify:linux:debian
```

تثبيت حزمة DEB:

```bash
sudo apt install ./src-tauri/target/release/bundle/deb/*.deb
```

### إنتاج الصيغ الثلاث على جهاز Linux واحد

إذا كانت أدوات التغليف الثلاث مثبتة (`dpkg-deb` و`rpmbuild` ومتطلبات Tauri)، استخدم:

```bash
npm run bundle:linux:all
npm run verify:linux:all
```

### توافق AppImage

ملف AppImage لا يحتاج تثبيت مكتبات التطبيق عبر مدير الحزم، لكنه لا يضمّن `glibc`. لذلك يجب بناء AppImage على أقدم توزيعة مستهدفة توفر WebKitGTK 4.1. يوفر سير عمل GitHub Actions في `.github/workflows/linux-packages.yml` بناء DEB وAppImage على Ubuntu 22.04 كخط أساس أقدم من Fedora الحديثة. AppImage المبني محليًا على Fedora مناسب لاختبار Fedora والأنظمة الأحدث المتوافقة، ولا ينبغي اعتباره تلقائيًا مناسبًا للتوزيعات الأقدم.

### فحص حزمة RPM قبل تثبيتها

```bash
rpm -qpi ./src-tauri/target/release/bundle/rpm/*.rpm
rpm -qp --requires ./src-tauri/target/release/bundle/rpm/*.rpm
rpm -qlp ./src-tauri/target/release/bundle/rpm/*.rpm
```

تأكد من تثبيت التطبيق وتشغيله من قائمة التطبيقات بعد التثبيت، لا من مجلد البناء فقط. اختبر أيضًا الإشعارات، وأيقونة منطقة النظام، ومراقبة الحافظة في جلسة GNOME/Wayland الفعلية.

## أدوات الوسائط

يتولى التطبيق إدارة تنزيل yt-dlp وFFmpeg من صفحة الإعدادات عندما تتوفر حزمة رسمية مناسبة لنظام التشغيل والمعمارية. ويمكن استخدام تثبيت نظام موثوق عبر `PATH` عند الحاجة.

- yt-dlp: <https://github.com/yt-dlp/yt-dlp>
- FFmpeg: <https://ffmpeg.org/>

تنزيل FFmpeg التلقائي مهيأ للأصول التي يوفرها المشروع حاليًا على Linux x86_64 وLinux ARM64 وWindows x86_64 وWindows ARM64. على macOS ثبّت FFmpeg وFFprobe من مدير حزم موثوق، مثل Homebrew (`brew install ffmpeg`)، واجعلهما متاحين عبر `PATH`.

لا تستخدم ملفات Cookies إلا لحسابات تملكها أو لديك إذن باستخدامها. تعامل مع ملفات `cookies.txt` كبيانات اعتماد سرية، ولا ترفعها إلى Git أو تشاركها.

## أوامر الفحص والاختبار

كل الأوامر التالية تبدأ من جذر المستودع:

```bash
# فحص ملفات الواجهة والأنواع
npm run check

# اختبارات Node المساعدة وفحوصات إعدادات المشروع
npm test

# التأكد من تطابق أرقام الإصدارات
npm run check:version

# تنسيق Rust دون تعديل الملفات
cargo fmt --manifest-path src-tauri/Cargo.toml -- --check

# فحص Clippy لجميع الأهداف
cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets

# اختبارات Rust الوحدوية والتكاملية
cargo test --manifest-path src-tauri/Cargo.toml

# فحص بناء الخلفية
cargo check --manifest-path src-tauri/Cargo.toml

# بناء الواجهة للإنتاج
npm run build
```

لتطبيق تنسيق Rust بعد مراجعة التغييرات المقترحة، احذف `--check`:

```bash
cargo fmt --manifest-path src-tauri/Cargo.toml
```

اختبارات التكامل الموجودة في `src-tauri/tests/` تستخدم أدوات وهمية وملفات fixtures ثابتة؛ لا تتطلب تنزيل فيديو حقيقي أو اتصالًا بـYouTube.

### قائمة قبول يدوية قبل الإصدار

بعد نجاح الاختبارات الآلية، نفّذ هذه الحالات على نسخة تطوير فعلية. اختبر على Linux وWindows على الأقل قبل نشر إصدار عام:

1. ابدأ مهمتين نشطتين وخمس مهام منتظرة؛ اضغط Pause All وتأكد من عدم بدء مهمة جديدة، ثم Resume All وتحقق من ترتيب العودة.
2. ابدأ تنزيلين بعناوين متشابهة، وألغِ أحدهما؛ يجب ألا تتأثر الملفات الجزئية للآخر.
3. ألغِ أثناء دمج FFmpeg؛ تأكد من عدم بقاء عمليات yt-dlp أو FFmpeg أو FFprobe التابعة بعد انتهاء الإلغاء.
4. أرسل عدة أوامر تنزيل متزامنة وتأكد من عدم تجاوز حد التزامن المحدد.
5. اجعل تشغيل أداة مهمة منتظرة يفشل، وتأكد من انتقالها إلى حالة فشل برسالة مفهومة.
6. اختبر مسار نجاح yt-dlp دون ملف ناتج صالح؛ يجب ألا تظهر حالة مكتمل أو يُسجل مجلد الحفظ كملف.
7. اطلب ترجمة غير متوفرة وتأكد من عدم تسجيلها كترجمة نُزّلت بنجاح.
8. نزّل الرابط نفسه مرتين، ثم أعد تشغيل التطبيق؛ يجب أن يظهر السجلان مستقلين.
9. شغّل التطبيق دون ملف إعدادات، وأكمل معالج البدء؛ يجب ألا يظهر مرة أخرى بعد إعادة التشغيل.
10. غيّر صيغة الفيديو والصوت ومعدل MP3، ثم تحقق من الملف الناتج وليس من اختيار الواجهة فقط.
11. اختبر حالات النجاح والأخطاء والإشعارات بالعربية والإنجليزية.
12. اختبر فشل الشبكة أو checksum أو فك أرشيف FFmpeg؛ يجب الاحتفاظ بالأداة السابقة وعدم إظهار نجاح التحديث.

سجّل النظام وإصدار التطبيق ونتيجة كل حالة عند إجراء اختبار قبول لإصدار جديد.

## إدارة رقم الإصدار

`package.json` هو المصدر الأساسي لرقم إصدار الواجهة. تعرض الـSidebar هذا الرقم مباشرة، بينما يجب أن تبقى بيانات Tauri وCargo وملفات lock متوافقة معه.

بعد تعديل `version` في `package.json`، نفّذ:

```bash
npm run version:sync
npm run check:version
```

يقوم الأمر الأول بمزامنة `package-lock.json` و`src-tauri/tauri.conf.json` و`src-tauri/Cargo.toml` وبيان الحزمة في `Cargo.lock`. ويؤكد الأمر الثاني عدم وجود اختلاف.

## بيانات التطبيق المحلية

يخزن التطبيق الإعدادات وسجل التنزيلات في مجلد بيانات المستخدم الذي يحدده النظام، تحت مجلد `AHS-MediaDL`. تختلف المسارات التفصيلية بين Linux وWindows وmacOS. لا تضع قواعد البيانات أو ملفات الإعدادات أو سجلات التشغيل في المستودع.

## بنية المستودع

```text
AHS-MediaDL/
├── .github/workflows/ci.yml       # فحوصات CI
├── assets/                        # الأيقونات والموارد
├── scripts/                       # أدوات مزامنة وفحص الإصدار
├── src/                           # واجهة Svelte
│   └── lib/
│       ├── components/            # مكونات الواجهة
│       ├── locales/               # العربية والإنجليزية
│       ├── pages/                 # صفحات التطبيق
│       ├── stores/                # حالة التطبيق
│       └── utils.ts               # أدوات الواجهة
├── src-tauri/
│   ├── icons/                     # أيقونات الحزم
│   ├── src/                       # الخلفية Rust
│   │   ├── binaries.rs            # إدارة الأدوات الخارجية
│   │   ├── commands.rs            # أوامر Tauri
│   │   ├── database.rs            # SQLite والسجل
│   │   ├── downloader.rs          # الطابور ومحرك التنزيل
│   │   ├── inspect.rs             # فحص الوسائط
│   │   ├── process.rs             # تشغيل العمليات بمهلة ومخرجات محدودة
│   │   ├── search.rs              # البحث
│   │   └── settings.rs            # إعدادات التطبيق
│   └── tests/                    # اختبارات تكامل وfixtures
├── static/                        # موارد ثابتة للواجهة
├── package.json
├── package-lock.json
└── README.md
```

## CI

يعمل GitHub Actions عند فتح Pull Request أو الدفع إلى المستودع. يشغّل فحوصات Rust (fmt وClippy والاختبارات وcheck) وفحوصات الواجهة (Svelte check والاختبارات والبناء) على Linux وWindows وmacOS. راجع `.github/workflows/ci.yml` لمكونات النظام المثبتة في كل منصة.

## المساهمة

1. أنشئ فرعًا مستقلًا للتغيير.
2. أضف اختبارًا للسلوك الجديد أو للإصلاح كلما أمكن.
3. شغّل أوامر الفحوصات المذكورة أعلاه.
4. افتح Pull Request يوضح المشكلة والتغيير وخطوات الاختبار.

## الترخيص

المشروع مرخص بموجب MIT License. راجع ملف `LICENSE` للتفاصيل.

## إخلاء مسؤولية

هذا التطبيق أداة عامة لإدارة تنزيل الوسائط. المستخدم مسؤول عن الالتزام بشروط المنصة وحقوق النشر والقوانين المحلية، واستخدام الحسابات وملفات Cookies التي يملك صلاحية استخدامها فقط.
