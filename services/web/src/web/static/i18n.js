// Level 3 · Aware
// Every word on the page in both languages, and which language a visitor gets.
//
// index.html marks each text with a key, such as data-text="aboutHeading". app.js fills them in.

export const TEXT = {
  en: {
    pageTitle: "Live traffic, tracked by a small model",
    videoLabel: "Live video from a Caltrans highway camera",
    timeLocale: "en-US",
    localTime: (time) => `${time} in Los Angeles`,
    vehicles: { car: "car", truck: "truck", bus: "bus", motorcycle: "motorcycle" },

    heading: "Live traffic",
    connecting: "Connecting to the camera",
    cameraDown: "The camera isn't answering. Trying again.",
    waitingForBoxes: "Video is live. Waiting for the boxes.",
    unsupported: "This browser can't play the camera. A current Chrome, Edge, Safari or Firefox can.",
    inView: "Vehicles in view",
    rate: "Frames checked per second",
    model: "Model",
    waiting: "waiting",
    aboutHeading: "(LIVE) vehicle detection on a Caltrans camera",
    aboutCamera:
      "A public Caltrans camera, about half a minute behind real time. A small detection model on one ARM server " +
      "finds the vehicles and follows them from frame to frame. A box keeps its number for as long as the tracker " +
      "is sure that it's the same vehicle.",
    aboutVideo: "Your browser gets the video straight from Caltrans. This site sends only the boxes.",
    aboutOwner: "A personal project. Caltrans doesn't run it and isn't affiliated with it.",
    repoLink: "GitHub repo link",
  },
  ja: {
    pageTitle: "道路カメラのライブ車両検出",
    videoLabel: "Caltransの道路カメラのライブ映像",
    timeLocale: "ja-JP",
    localTime: (time) => `ロサンゼルス ${time}`,
    vehicles: { car: "車", truck: "トラック", bus: "バス", motorcycle: "バイク" },

    heading: "ライブカメラ",
    connecting: "カメラに接続しています",
    cameraDown: "カメラが応答しません。再接続しています。",
    waitingForBoxes: "映像を再生中です。検出結果を待っています。",
    unsupported: "このブラウザーでは再生できません。最新のChrome、Edge、Safari、Firefoxをご利用ください。",
    inView: "映っている車両",
    rate: "1秒あたりの検出フレーム数",
    model: "モデル",
    waiting: "待機中",
    aboutHeading: "(ライブ) Caltrans公開カメラの車両検出",
    aboutCamera:
      "カリフォルニア州交通局（Caltrans）が公開している道路カメラの映像です。実際より30秒ほど遅れて表示されます。" +
      "1台のARMサーバーで動く小型の検出モデルが車両を見つけ、フレームごとに追跡します。" +
      "同じ車両と判断できる間は、枠の番号は変わりません。",
    aboutVideo: "映像はCaltransからブラウザーに直接届きます。このサイトが送るのは枠の情報だけです。",
    aboutOwner: "個人プロジェクトです。Caltransが運営するものではなく、提携関係もありません。",
    repoLink: "GitHubリポジトリ",
  },
};

const STORAGE_KEY = "language";

/** The visitor's own choice comes first, then the languages their browser asks for, in their
 *  order of preference ("ja-JP" counts as "ja"). English if we have none of them.
 */
export function preferredLanguage() {
  const wanted = [savedLanguage(), ...navigator.languages.map((tag) => tag.split("-")[0])];
  return wanted.find((code) => Object.hasOwn(TEXT, code)) ?? "en";
}

// Browsers that block site data throw an error here. The page then works, but forgets the choice.
function savedLanguage() {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveLanguage(code) {
  try {
    localStorage.setItem(STORAGE_KEY, code);
  } catch {
    // nothing to do: the switch still works until the page is closed
  }
}
