/**
 * 鳥海国定公園 体験ガイドAI 実地実験のアンケート（第2版）を Google フォームで作る。
 * 設計：docs/superpowers/specs/2026-10-25-survey-questionnaire.md
 *
 * 使い方（研究用アカウントで）
 *   1. https://script.google.com で「新しいプロジェクト」を作り、このファイルの中身をすべて貼り付けて保存する
 *   2. 関数 createSurveyForms を選んで「実行」。初回は権限の確認（フォーム・ドライブ・スプレッドシート）を許可する
 *   3. 実行ログに、フォームA・B の編集用 URL・回答用 URL と、参加番号ごとの QR の一覧（スプレッドシート）の URL が出る
 *
 * 作られるもの（ドライブのフォルダ「鳥海体験ガイド 実地実験」の中）
 *   - フォームA（体験ガイドAI のグループ）とフォームB（ChatGPT のグループ）
 *   - 回答の集計スプレッドシート（A と B の回答が別のシートに入る）
 *   - 参加番号と QR の一覧のスプレッドシート（参加番号が自動で入る回答用リンクと、その QR）
 *
 * 注意
 *   - 何度実行しても、そのたびに新しいフォームが作られる（既存のものは消さない）
 *   - 使用許諾条件の文面は docs/research/cps-software-license.txt から一字も変えずに入れている
 *   - QR の画像は api.qrserver.com で作る（URL に入るのは参加番号だけ）
 */

/** 参加番号をいくつ用意するか（A・B それぞれ）。 */
var PARTICIPANTS_PER_GROUP = 30;

/** 参加者に見えるフォームの題（A・B 共通。どちらのグループかは見せない）。 */
var PUBLIC_TITLE = '鳥海国定公園 おでかけ計画のアンケート';

/** CPS研ソフトウェア使用許諾条件（原文のまま。docs/research/cps-software-license.txt）。 */
var LICENSE_TEXT = `ソフトウェアのご利用にあたっては，下記の使用許諾条件にご同意ください．

CPS研ソフトウェア使用許諾条件

秋田県立大学 サイバーフィジカルシステム研究室（以下，CPS研）は，次の条件や制限のもとで，当該研究室で管理・公開するプロジェクト等による成果物の全てまたは一部を無償で使用することを許諾します．

CPS研ソフトウェアの定義
CPS研で管理しているソースプログラム，オブジェクトプログラム，仕様書，設計書，データ，実行結果，およびマニュアルなどの内，インターネット上に公開しているソフトウェアをCPS研ソフトウェアと呼びます．

無保証
CPS研ソフトウェアは，その品質や性能あるいは実行結果について，利用者に対してはいかなる保証もされていません．利用者は自己の責任において使用することに同意することとし，もし使用することにより損害が生じた場合には，第三者への損害や被害の修復も含み，その結果責任は全て利用者に帰することとします．

データの収集と利用
CPS研ソフトウェアの利用によって生じたデータは自動的に収集され，CPS研ソフトウェアの品質向上および研究発表に用いられます．

個人情報の取り扱い
個人情報とは
氏名，所属，Eメールアドレス，住所等，特定の利用者個人を識別することができる情報をいいます．
個人情報の収集
ダウンロードのページでは，氏名，所属，Eメール，住所などをご提供いただいた上ソフトウェアを入手いただく場合がございます．
お問い合せのページでは，回答させていただくためのご連絡先など，個人情報をご提供いただく場合がございます．
個人情報の管理
収集させていただいた個人情報は，適切かつ慎重に管理し，個人情報に対する不正なアクセス，個人情報の紛失，破壊，改ざん，漏洩などの危険を防止するために，必要かつ適切な対策を実施いたします．
個人情報の第三者への開示
利用者からご提供いただきました個人情報は，次のいずれかの場合を除き，第三者に対して開示いたしません．
利用者本人の同意がある場合．
利用者に明示した利用目的を実現するために，事前に秘密保持契約を締結した業務委託先等に必要な範囲で開示する場合．
利用者個人を特定できない状態に加工した統計的なデータとして利用する場合．
法令等により開示を求められた場合．
人の生命，身体または財産等の重大な利益を保護するために緊急に必要がある場合．

利用者が本使用許諾条件に違反した場合
利用者が本使用許諾条件に違反した場合には，利用者は，CPS研がその状態を是正するために必要と認めて行う措置に無条件に従うものとします．

利用者が，上記の使用許諾条件に同意する場合には，下の「同意する」をクリックしてください．この場合，利用者は使用許諾条件にしたがった利用のみが許諾され，これに違反した場合には，法的措置をとられることに異議のないものとみなします．`;

var RESEARCH_NOTE = [
  '【研究へのご協力のお願い】',
  '秋田県立大学 サイバーフィジカルシステム研究室では、鳥海国定公園の体験を提案するシステムの研究を行っています。システムを使う前と後に、短い質問にお答えください（システムを使う時間を含めて全体で12分ほどです）。18歳以上の方にお願いしています。',
  '・ご協力は任意です。答えたくない質問は飛ばせます。途中でやめても構いません。',
  '・お名前や連絡先はうかがいません。回答と、システムでのやり取り（会話とプラン）を参加番号で結びつけ、統計的に処理します。個人が分かる形では公表しません。',
  '・お名前をうかがわないため、送信後に特定の方の回答を取り消すことはできません。',
  '・アプリの画面で相談を削除しても、研究用の匿名の記録は残ります。',
  '・ご協力いただいた方に、粗品（クリアファイル）をお渡しします。',
  '・問い合わせ先：秋田県立大学 サイバーフィジカルシステム研究室 haruka.ogawa@cps.akita-pu.ac.jp'
].join('\n');

var TASK_TEXT = [
  'ここで実験者に端末をお渡しください。システムの画面を開きます。',
  '',
  '【課題】鳥海国定公園で過ごす日帰りの予定（今日このあと、または近いうちのおでかけ）を、ご自身の希望に合わせて相談し、プランを作ってください（目安8分）。',
  '',
  '終わったら、この画面に戻って「次へ」を押してください。'
].join('\n');

var AGREE_5 = ['1', '2', '3', '4', '5'];
var AGREE_HELP = '1 まったくそう思わない　2 あまりそう思わない　3 どちらともいえない　4 ややそう思う　5 とてもそう思う';

function createSurveyForms() {
  var folder = DriveApp.createFolder('鳥海体験ガイド 実地実験 ' + Utilities.formatDate(new Date(), 'Asia/Tokyo', 'yyyy-MM-dd HH:mm'));
  var responses = SpreadsheetApp.create('鳥海体験ガイド 実地実験 回答');
  moveToFolder_(responses.getId(), folder);

  var formA = buildForm_('A', '【A：体験ガイドAI】鳥海国定公園 アンケート', folder, responses);
  var formB = buildForm_('B', '【B：ChatGPT】鳥海国定公園 アンケート', folder, responses);

  var qr = SpreadsheetApp.create('鳥海体験ガイド 実地実験 参加番号とQR');
  moveToFolder_(qr.getId(), folder);
  writeLinks_(qr, formA, 'A');
  writeLinks_(qr, formB, 'B');
  var first = qr.getSheetByName('シート1') || qr.getSheetByName('Sheet1');
  if (first) qr.deleteSheet(first);

  Logger.log('フォルダ: ' + folder.getUrl());
  Logger.log('フォームA 編集: ' + formA.form.getEditUrl());
  Logger.log('フォームA 回答: ' + formA.form.getPublishedUrl());
  Logger.log('フォームB 編集: ' + formB.form.getEditUrl());
  Logger.log('フォームB 回答: ' + formB.form.getPublishedUrl());
  Logger.log('回答の集計: ' + responses.getUrl());
  Logger.log('参加番号とQR: ' + qr.getUrl());
}

/** group は 'A' か 'B'。戻り値は { form, numberItem }。 */
function buildForm_(group, fileName, folder, responses) {
  var form = FormApp.create(fileName);
  moveToFolder_(form.getId(), folder);
  form.setTitle(PUBLIC_TITLE);
  form.setDescription('');
  form.setCollectEmail(false);
  form.setLimitOneResponsePerUser(false);
  form.setAllowResponseEdits(false);
  form.setShowLinkToRespondAgain(false);
  form.setPublishingSummary(false);
  form.setProgressBar(true);
  form.setConfirmationMessage('ご協力ありがとうございました。実験者に端末をお返しください。');
  try {
    form.setRequireLogin(false); // Google Workspace のアカウントでだけ使える設定。個人のアカウントでは無視される
  } catch (e) {}

  // ---- 0. 使用許諾と研究の説明（1ページ目） ----
  form.addSectionHeaderItem().setTitle('ソフトウェアの使用許諾条件').setHelpText(LICENSE_TEXT);
  form.addCheckboxItem()
    .setTitle('同意する')
    .setChoiceValues(['同意する'])
    .setRequired(true);
  form.addSectionHeaderItem().setTitle('研究へのご協力のお願い').setHelpText(RESEARCH_NOTE);
  var numberItem = form.addTextItem()
    .setTitle('参加番号（カードに書かれた番号）')
    .setHelpText('はじめから入っています。そのまま進んでください。')
    .setRequired(true)
    .setValidation(FormApp.createTextValidation()
      .setHelpText(group + '-012 の形で入力してください')
      .requireTextMatchesPattern('^' + group + '-[0-9]{3}$')
      .build());

  // ---- 1. 使う前の質問 ----
  form.addPageBreakItem().setTitle('システムを使う前に（2問）');
  form.addMultipleChoiceItem()
    .setTitle('これから計画するのは、どのおでかけですか')
    .setChoiceValues(['今日このあと', '明日', '明後日以降', '特に予定はない'])
    .setRequired(true);
  form.addCheckboxItem()
    .setTitle('その日を、どんな時間にしたいですか。近いものを2つまで選んでください')
    .setChoiceValues([
      '景色を眺め、五感で味わう',
      '知る・なるほどと思う',
      '体を動かす・やりきる',
      'のんびり、ひと息つく',
      '土地の暮らし・信仰にふれる',
      'ここでしかできないこと',
      '特に決めていない'
    ])
    .setValidation(FormApp.createCheckboxValidation()
      .setHelpText('2つまで選んでください')
      .requireSelectAtMost(2)
      .build())
    .setRequired(true);

  // ---- 移るページ ----
  form.addPageBreakItem().setTitle('システムを使ってください').setHelpText(TASK_TEXT);

  // ---- 2. 使った後の質問 ----
  form.addPageBreakItem().setTitle('システムを使ったあとに');
  var doneItem = form.addMultipleChoiceItem()
    .setTitle('プランは最後までできましたか')
    .setRequired(true);
  var ratingPage = form.addPageBreakItem().setTitle('できたプランについて');
  form.addScaleItem()
    .setTitle('できたプランに、全体としてどのくらい満足していますか')
    .setBounds(1, 5)
    .setLabels('まったく満足していない', 'とても満足している')
    .setRequired(true);
  form.addGridItem()
    .setTitle('このプランで出かけたら、次のような時間を過ごせそうですか')
    .setHelpText(AGREE_HELP)
    .setRows([
      '景色を眺め、五感で味わう時間',
      '何かを知り、なるほどと思える時間',
      '体を動かし、やりきったと思える時間',
      'のんびりと、ひと息つける時間',
      '土地の暮らしや信仰にふれる時間',
      'ここでしかできない時間'
    ])
    .setColumns(AGREE_5)
    .setRequired(true);
  form.addGridItem()
    .setTitle('このシステムとプランについて、あてはまるものを選んでください')
    .setHelpText(AGREE_HELP)
    .setRows([
      'このプランは、自分の好みや希望に合っている',
      '自分では見つけられなかった体験を知ることができた',
      'このプランは、その日に実際に回れそうだと思う',
      'このプランで実際に出かけたい',
      'このシステムは、鳥海国定公園に詳しいと感じた',
      'やり取りを通して、自分の好みや希望を分かってくれたと感じた',
      '提案された体験で、何をして何を感じられるかが具体的に想像できた'
    ])
    .setColumns(AGREE_5)
    .setRequired(true);

  // ---- 3. あなたについて ----
  var aboutPage = form.addPageBreakItem().setTitle('あなたについて');
  doneItem.setChoices([
    doneItem.createChoice('できた', ratingPage),
    doneItem.createChoice('途中まで', ratingPage),
    doneItem.createChoice('できなかった', aboutPage)
  ]);
  form.addMultipleChoiceItem()
    .setTitle('年代')
    .setChoiceValues(['18〜19歳', '20代', '30代', '40代', '50代', '60代', '70代以上'])
    .setRequired(true);
  form.addMultipleChoiceItem()
    .setTitle('性別')
    .setChoiceValues(['女性', '男性', 'その他', '答えたくない'])
    .setRequired(false);
  form.addMultipleChoiceItem()
    .setTitle('お住まい')
    .setChoiceValues(['秋田県', '山形県', 'その他の都道府県', '日本国外'])
    .setRequired(true);
  form.addCheckboxItem()
    .setTitle('今回の同行者（あてはまるものすべて）')
    .setChoiceValues(['ひとり', '家族（大人のみ）', '家族（子ども連れ）', '友人・知人', 'その他'])
    .setRequired(true);
  form.addMultipleChoiceItem()
    .setTitle('鳥海国定公園（鳥海山周辺）に来たのは')
    .setChoiceValues(['今回が初めて', '2〜4回目', '5回以上', '地元に住んでいる'])
    .setRequired(true);
  form.addMultipleChoiceItem()
    .setTitle('生成AI（ChatGPT など）を使う頻度')
    .setChoiceValues(['ほぼ毎日', '週に数回', '月に数回', 'ほとんど使わない', '使ったことがない'])
    .setRequired(true);
  form.addParagraphTextItem()
    .setTitle('ご意見があればお書きください')
    .setHelpText('ご自身が特定できることは書かないでください。')
    .setRequired(false);

  // ---- 4. 実験者記入（B のみ） ----
  if (group === 'B') {
    form.addPageBreakItem()
      .setTitle('実験者が記入します')
      .setHelpText('ここからは実験者が入力します。端末を実験者にお返しください。');
    form.addParagraphTextItem()
      .setTitle('ChatGPT との会話の全文（実験者記入）')
      .setHelpText('ChatGPT の画面から会話の全文をコピーして貼り付ける（最後のプランを含む）。プランができなかった場合も、会話をそのまま貼る。')
      .setRequired(true);
  }

  form.setDestination(FormApp.DestinationType.SPREADSHEET, responses.getId());
  return { form: form, numberItem: numberItem };
}

/** 参加番号ごとの回答用リンク（参加番号が入った状態）と QR を1枚のシートに書く。 */
function writeLinks_(ss, built, group) {
  var sheet = ss.insertSheet('フォーム' + group);
  sheet.appendRow(['参加番号', '回答用リンク（参加番号入り）', 'QR']);
  for (var i = 1; i <= PARTICIPANTS_PER_GROUP; i++) {
    var number = group + '-' + ('00' + i).slice(-3);
    var url = built.form.createResponse()
      .withItemResponse(built.numberItem.createResponse(number))
      .toPrefilledUrl();
    sheet.appendRow([number, url, '']);
    var row = sheet.getLastRow();
    sheet.getRange(row, 3).setFormula('=IMAGE("https://api.qrserver.com/v1/create-qr-code/?size=200x200&data="&ENCODEURL(B' + row + '))');
    sheet.setRowHeight(row, 160);
  }
  sheet.setColumnWidth(1, 90);
  sheet.setColumnWidth(2, 360);
  sheet.setColumnWidth(3, 170);
}

function moveToFolder_(fileId, folder) {
  DriveApp.getFileById(fileId).moveTo(folder);
}
