# شرح الملف: `app/data_reader.py`

## وظيفة الملف
يتولى قراءة ملف مخرجات محرك الكشف (`detection/engine/output/detection_results.jsonl`) بصيغة JSONL، والتحقق من صلاحية السجلات دون تعديل صيغتها أو اختراع حقول غير موجودة، ثم إنتاج ملخص إحصائي وقائمة الأجهزة المتصلة حاليًا.

## أهم المكوّنات والدوال
- `DEFAULT_RESULTS_PATH`: المسار الافتراضي لملف `detection_results.jsonl` محسوب نسبيًا من موقع الملف داخل المشروع.
- `_is_valid_record(record)`: يتحقق من أن السطر المحلّل كائن JSON (`dict`) ويحتوي على الحقول الأساسية المطلوبة (`event_type` ضمن القيم الثلاث المعتمدة، `severity` ضمن المستويات الأربعة، `timestamp` نصي غير فارغ، `indicators` قائمة).
- `_compute_connected_devices(records)`: يعيد تتبع تسلسل أحداث `device_connected` و`device_disconnected` حسب `device.device_path` لاستنتاج الأجهزة المتصلة حاليًا، مع ربط `input_device` وأعلى خطورة عند ورود `behavior_report`.
- `summarize_records(records)`: يحسب الحالة العامة (`overall_status`: `idle` أو `normal` أو `warning` أو `high`)، وعدد الأحداث، والتنبيهات (`low + medium + high`)، وتوزيعات الخطورة وأنواع الأحداث.
- `read_detection_results(file_path=None)`: الدالة الرئيسية لقراءة الملف سطرًا بسطر؛ تتجاهل الأسطر الفارغة، وتتحمل وجود سطر أخير غير مكتمل أو غير صالح دون تعطيل باقي السجل التاريخي، وتميّز الحالات: `missing`، `empty`، `read_error`، `invalid_data`، `partial_error`، و`ok`.

## البيانات التي يستقبلها أو ينتجها
- **المدخلات**: مسار ملف اختياري (`file_path`) أو `DEFAULT_RESULTS_PATH` بصيغة JSONL.
- **المخرجات**: قاموس `dict` موحد يضم `status`، `is_demo` (`False`)، `source` (المسار، وجود الملف، قابلية القراءة، الحجم، آخر تعديل)، `events` (قائمة من `{"line_number": int, "event": dict}` دون تعديل كائن الحدث الأصلي)، `invalid_lines`، `invalid_line_count`، `last_line_incomplete`، `error_message`، و`stats`.

## علاقته بباقي ملفات التطبيق
- يستدعيه `app/server.py` عند طلب `/api/events`.
- يستورد `app/demo_data.py` دالة `summarize_records` منه لضمان توحيد حساب الإحصائيات بين الوضع الحي والوضع التجريبي.
- يختبره `app/tests/test_app.py` عبر مجموعة `DataReaderTests`.

## طريقة التشغيل أو التحقق منه
يمكن التحقق من عمله عبر تشغيل الاختبارات من جذر المشروع:

```bash
python -m unittest app.tests.test_app.DataReaderTests -v
```
