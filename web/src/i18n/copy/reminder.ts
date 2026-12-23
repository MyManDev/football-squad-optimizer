import type { MessageSchema } from "../messageSchema";

export const en = {
  label: "Reminder",
  on: "Reminder On",
  title: "How to Get Notifications",
  back: "Back to Member",
  statusOff: "Off",
  statusOn: "On. The notification comes 3 hours before the deadline.",
  statusUnsupported:
    "This browser cannot show notifications. On an iPhone, add the site to the home screen first (step 2).",
  statusDenied:
    "Notifications are blocked for this site. Allow them in the browser's site settings, then switch on again.",
  step1Title: "Switch on and Allow",
  step1:
    "Switch the reminder on. The browser asks whether this site may send notifications: tap Allow.",
  allowWord: "Allow",
  step2Title: "On an iPhone: add to the home screen first",
  step2:
    "In Safari tap Share, then Add to Home Screen. Open SquadOpt from that icon and switch the reminder on there.",
  addWord: "Add",
  step3Title: "What Arrives",
  step3: "Three hours before each deadline, one notification. Tap it and your page opens.",
  step3WithNews:
    "Three hours before each deadline, one notification. With squad news on, one more whenever a player in your squad has news. Tap it and your page opens.",
  sampleTitle: "GW11: 3 Hours Left",
  sampleBody: "Your plan is ready.",
  newsLabel: "Squad News",
  newsOn:
    "On. A notification comes when a player in your squad is injured, banned, doubtful or back.",
  newsOff:
    "Off. Switch on to hear when a player in your squad is injured, banned, doubtful or back.",
  newsExampleTitle: "A Squad News Example",
  newsExample: "The player's name and news; a tap opens your page.",
  newsSampleTitle: "Coyle injured",
  newsSampleBody: "Expected back 29 Dec",
} as const;

export const tr: MessageSchema<typeof en> = {
  label: "Hatırlatma",
  on: "Hatırlatma açık",
  title: "Bildirimleri nasıl alırsın",
  back: "Üyeye dön",
  statusOff: "Kapalı",
  statusOn: "Açık. Bildirim son tarihten 3 saat önce gelir.",
  statusUnsupported:
    "Bu tarayıcı bildirim gösteremiyor. iPhone'da önce siteyi ana ekrana ekle (2. adım).",
  statusDenied:
    "Bu site için bildirimler engellenmiş. Tarayıcının site ayarlarından izin ver, sonra tekrar aç.",
  step1Title: "Aç ve izin ver",
  step1:
    "Hatırlatmayı aç. Tarayıcı bu sitenin bildirim gönderebilir mi diye sorar: İzin ver'e dokun.",
  allowWord: "İzin ver",
  step2Title: "iPhone'da: önce ana ekrana ekle",
  step2:
    "Safari'de Paylaş'a, sonra Ana Ekrana Ekle'ye dokun. SquadOpt'u o simgeden aç ve hatırlatmayı oradan aç.",
  addWord: "Ekle",
  step3Title: "Ne gelir",
  step3: "Her son tarihten 3 saat önce bir bildirim. Dokununca sayfan açılır.",
  step3WithNews:
    "Her son tarihten 3 saat önce bir bildirim. Kadro haberleri açıksa, kadrondaki bir oyuncu için haber çıktığında bir bildirim daha. Dokununca sayfan açılır.",
  sampleTitle: "GW11: son 3 saat",
  sampleBody: "Planın hazır.",
  newsLabel: "Kadro haberleri",
  newsOn:
    "Açık. Kadrondaki bir oyuncu sakatlanınca, ceza alınca, şüpheli olunca ya da dönünce bildirim gelir.",
  newsOff:
    "Kapalı. Kadrondaki bir oyuncu sakatlanınca, ceza alınca, şüpheli olunca ya da dönünce haber almak için aç.",
  newsExampleTitle: "Kadro haberi örneği",
  newsExample: "Kadrondaki oyuncunun adı ve haberi; dokununca sayfan açılır.",
  newsSampleTitle: "Coyle sakat",
  newsSampleBody: "Dönüş: 29 Aralık",
};
