/**
 * 建立「測試報名表單」+ 後台試算表 (Google Apps Script)
 * ----------------------------------------------------------
 * 用途：做一個欄位跟正式報名表單一模一樣的「測試表單」，
 *      並把回覆連到一張 Google 試算表（你的後台），
 *      這樣用 gform_signup.py 把資料送進測試表單後，
 *      打開試算表就能逐欄檢查內容是否正確，不會動到正式報名表。
 *
 * 怎麼用：
 *  1. 連結一開時，先在電腦跑：
 *        python3 gform_signup.py inspect "https://forms.gle/本週連結"
 *     會產生 test_form_fields.js
 *  2. 打開 https://script.google.com → 新增專案 → 把「本檔整段」貼進去
 *  3. 用 test_form_fields.js 的內容，取代下方的 var FIELDS = [...] 那一段
 *  4. 上方選 createTestForm → 執行（第一次會要求授權，按允許）
 *  5. 執行後看「執行紀錄 (Logs)」，會印出：
 *        - 測試表單填寫網址  ← 拿這個給 gform_signup.py submit 用
 *        - 後台試算表網址    ← 打開它檢查送進來的資料
 */

// ↓↓↓ 把 test_form_fields.js 的內容貼來這裡，取代這個範例 ↓↓↓
var FIELDS = [
  { "type": 0, "label": "姓名", "required": true,  "options": [] },
  { "type": 0, "label": "電話", "required": true,  "options": [] },
  { "type": 2, "label": "梯次", "required": true,  "options": ["第一梯", "第二梯"] },
  { "type": 4, "label": "餐點(可複選)", "required": false, "options": ["披薩", "可樂", "沙拉"] }
];
// ↑↑↑ 取代到這裡 ↑↑↑

var FORM_TITLE = "測試報名表單";          // 想改測試表單名稱就改這
var SHEET_TITLE = "測試報名_後台回覆";    // 想改後台試算表名稱就改這

function createTestForm() {
  var form = FormApp.create(FORM_TITLE);
  form.setAcceptingResponses(true);
  form.setAllowResponseEdits(false);
  form.setLimitOneResponsePerUser(false);  // 允許同一人多次送（批次測試需要）

  FIELDS.forEach(function (f) {
    var item;
    switch (f.type) {
      case 0:  item = form.addTextItem();          break; // 簡答
      case 1:  item = form.addParagraphTextItem(); break; // 段落
      case 2:  item = form.addMultipleChoiceItem();break; // 單選
      case 3:  item = form.addListItem();          break; // 下拉
      case 4:  item = form.addCheckboxItem();      break; // 可複選
      case 9:  item = form.addDateItem();          break; // 日期
      case 10: item = form.addTimeItem();          break; // 時間
      default: item = form.addTextItem();          break; // 其他一律當簡答
    }
    item.setTitle(f.label);
    if (f.required && item.setRequired) item.setRequired(true);
    if (f.options && f.options.length && item.setChoiceValues) {
      item.setChoiceValues(f.options);
    }
  });

  // 建一張試算表當後台，並把回覆連過去
  var ss = SpreadsheetApp.create(SHEET_TITLE);
  form.setDestination(FormApp.DestinationType.SPREADSHEET, ss.getId());

  Logger.log("==============================================");
  Logger.log("✅ 測試表單已建立");
  Logger.log("【測試表單填寫網址 (給 gform_signup.py submit 用)】");
  Logger.log(form.getPublishedUrl());
  Logger.log("【後台試算表 (打開檢查送進來的資料)】");
  Logger.log(ss.getUrl());
  Logger.log("【表單編輯網址 (要改題目時用)】");
  Logger.log(form.getEditUrl());
  Logger.log("==============================================");
}
