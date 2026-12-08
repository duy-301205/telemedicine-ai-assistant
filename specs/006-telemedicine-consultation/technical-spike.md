# Technical Spike — Zoom Meeting SDK for Web

**Ngày** — 2026-12-07 (UTC+7)

**Phạm vi** — Feature 006 Web + Mock AI, Component View trên desktop và Meeting Link dự phòng. Chỉ dùng môi trường cô lập, tài khoản thử và dữ liệu tổng hợp.

**Kết quả** — Live Spike S1–S4 đã đóng cho phạm vi meeting nội bộ trên React 18. Người dùng đã phê duyệt pin dependency. Xem phần đóng Spike cuối tài liệu để phân biệt phạm vi live và production OAuth.

## Account, Marketplace và hỗ trợ

- Bắt đầu trên **một Zoom developer account** với test host được phép tạo/bắt đầu Zoom Meetings và một participant thử. Người cấu hình cần là account owner, admin hoặc có vai trò Zoom for developers. Admin bật quyền SDK View/Edit. Marketplace dùng **General app**, bật **Features → Embed → Meeting SDK**, lấy Client ID/Client Secret ở Basic Information của môi trường development. Kiểm tra trạng thái activation/configuration và phạm vi test của app trên portal. Chỉ định host của cuộc họp riêng với quyền tác giả app. [Get credentials](https://developers.zoom.us/docs/meeting-sdk/get-credentials/)
- Zoom ghi nhận host Meetings Basic thường có tối đa 40 phút và 100 người trên tài khoản Basic. License, quyền cấp app, policy cuộc họp, số phiên đồng thời và điều kiện thanh toán phải kiểm trên tài khoản thử. Ưu tiên thử hai người cùng tài khoản trên quyền hiện có trước khi cân nhắc mua license. [Meeting limits](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0067966) · [Participant limits](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0068002)
- Bắt đầu một Zoom Meeting trong Component View cần JWT role 1 và ZAK của đúng host hoặc alternative host. Participant dùng role 0. Meeting yêu cầu đăng nhập có thể cần ZAK của participant; đăng ký có thể cần token riêng. Thử nội bộ trước với đúng chính sách tài khoản. Với meeting do account ngoài developer account tổ chức, Zoom yêu cầu app review và xác thực gắn người dùng. Kiểm user authorization/ZAK theo policy hiện hành. Quy trình OBF thuộc use case bot, nằm ngoài scope. Anonymous join exception là luồng xét duyệt đặc biệt, không giả định áp dụng. [Component View meetings](https://developers.zoom.us/docs/meeting-sdk/web/component-view/meetings-webinars/) · [ZAK](https://developers.zoom.us/docs/meeting-sdk/auth/zak/) · [Guest exception](https://developers.zoom.us/docs/meeting-sdk/auth/guest/)
- Tài liệu Zoom hỗ trợ React và mô tả Component View dành cho desktop. Ma trận browser có chia sẻ màn hình trên các desktop phù hợp, phụ thuộc browser/OS, và không hỗ trợ gửi màn hình trên mobile. Xác nhận Chrome/Edge desktop trước, thử Firefox/Safari nếu đưa vào phạm vi hỗ trợ, và ưu tiên Meeting Link trên mobile theo phạm vi đã duyệt. Không cam kết chạy E2EE trong SDK trên trình duyệt. [Web SDK](https://developers.zoom.us/docs/meeting-sdk/web/) · [Component View](https://developers.zoom.us/docs/meeting-sdk/web/component-view/) · [Browser support](https://developers.zoom.us/docs/meeting-sdk/web/browser-support/)

## Provisioning và xác thực

| Tiêu chí | A. Liên kết meeting đã tạo | B. Tạo meeting bằng REST |
| --- | --- | --- |
| Trải nghiệm và MT3 | Chủ trì tạo room trong Zoom, liên kết ở ca. Sau đó mở phiên hội chẩn trong Telemedicine. MT3 cần mở phiên, chỉnh xác nhận và lưu kết quả, nên luồng này đủ nếu host/join được chứng minh. | Ít thao tác chuẩn bị thủ công, đổi lại có thêm lỗi nhà cung cấp và quy trình khôi phục. Không cần cho điều kiện đo p95 báo cáo. |
| Credentials | SDK client ID/secret để ký, cộng cơ chế có quyền lấy ZAK đúng host để nhúng start. Việc liên kết meeting có sẵn loại bỏ quyền tạo meeting, nhưng cơ chế nhận ZAK an toàn vẫn phải chốt. | Quyền SDK/host như A, thêm OAuth dùng REST. Server-to-Server OAuth chỉ dùng cho tài khoản mà app quản lý, với quyền admin và scope tối thiểu, chẳng hạn `meeting:write:meeting:admin` cho create context phù hợp. |
| Host ownership và bảo mật | Gắn cuộc họp do chủ trì hoặc host hợp lệ dưới cấu hình tài khoản thử sở hữu. Xác minh quyền host theo tài khoản Zoom. Dùng host start qua phiên Zoom đã đăng nhập khi fallback, chỉ cấp participant link sau guard. | Xác định user sở hữu meeting khi gọi REST. Giữ host start URL tách khỏi participant link, tránh lưu hoặc gửi URL host trong projection thông thường. API ghi nhận start URL của regular user có thời hạn hai giờ. |
| Phức tạp, chi phí | Ít quyền và ít side effect từ xa. Chi phí phụ thuộc license, thời lượng và quyền của host, cần xác minh tài khoản. | Thêm quản lý credential/scope, lỗi API, giới hạn và đối soát khi kết quả mơ hồ. Nếu Zoom đã tạo room nhưng commit DB lỗi, dùng tham chiếu đã biết để đọc lại/đối soát hoặc xử lý thủ công. Không retry create mù và không giữ giao dịch DB khi gọi API. |

**Khuyến nghị tạm thời** — Thử A trong cùng tài khoản trước. B chỉ cân nhắc nếu Spike ghi nhận A không đáp ứng luồng host hoặc quy trình vận hành và người dùng duyệt phạm vi/chi phí phát sinh. [Meetings REST API](https://developers.zoom.us/docs/api/meetings/) · [S2S app](https://developers.zoom.us/docs/internal-apps/create/) · [Granular scopes](https://developers.zoom.us/docs/internal-apps/oauth-scopes-granular/)

- **Meeting SDK JWT** — Backend lấy meeting number từ tham chiếu nội bộ, kiểm tài khoản/phiên, RBAC, membership, ca, trạng thái và role bắt buộc, sau đó ký HS256. Role do backend suy ra. Tài liệu Zoom quy định `exp` và `tokenExp` tối thiểu 1800 giây sau `iat`, khuyến nghị tối đa 48 giờ. PoC kiểm lựa chọn gần mức tối thiểu cùng sai lệch đồng hồ và hành vi hết hạn. Cấp sát lúc join, tránh coi JWT đã cấp là thu hồi được qua đăng xuất Telemedicine. [Meeting SDK authorization](https://developers.zoom.us/docs/meeting-sdk/auth/)
- **ZAK** — Backend lấy trong luồng được tài khoản/host ủy quyền, theo app configuration và scope hiện hành. Tài liệu nêu regular-user ZAK mặc định hai giờ khi lấy từ API, cần đo và kiểm lại theo cấu hình. Gửi ZAK chỉ khi flow thực sự cần và chỉ đến người được phép. Không dùng chung danh tính host. [ZAK](https://developers.zoom.us/docs/meeting-sdk/auth/zak/)
- **REST OAuth** — Token OAuth dùng cho API Zoom như lấy ZAK hoặc quản lý meeting theo scope, trong phạm vi app được phê duyệt. S2S dùng account ID và credentials riêng ở server, access token một giờ. Với user authorization, dùng flow thích hợp và scope của người được ủy quyền. Không chuyển OAuth token cho trình duyệt. [OAuth 2.0](https://developers.zoom.us/docs/integrations/oauth/) · [Server-to-Server OAuth](https://developers.zoom.us/docs/internal-apps/s2s-oauth/)

## Môi trường và bằng chứng

| Hạng mục | Trạng thái | Bằng chứng hoặc bước kiểm tiếp |
| --- | --- | --- |
| Baseline frontend | VERIFIED | Lockfile hiện có React/React DOM 19.3.1, TypeScript 5.9.3, Vite 8.4.1 và plugin React 6.3.1. Node.js v22.17.1, npm 10.9.2. Đây là kiểm kê stack. |
| Zoom SDK version ứng viên | VERIFIED | npm public ghi 6.10.5 ở tag latest. `npm view @zoom/meetingsdk@6.10.5 version peerDependencies engines exports --json` xác nhận package có export `./embedded`, engine Node ≥18 và peer React/React DOM đúng 18.3.1. Nhà phát hành khuyến nghị ≥6.10.0 nếu dùng WebRTC video. Phiên bản production chờ Spike. [npm versions](https://www.npmjs.com/package/%40zoom/meetingsdk?activeTab=versions) |
| S1 — Account, Marketplace, license, nội bộ | BLOCKED | Chưa thấy cấu hình Zoom trong biến môi trường hoặc khóa cấu hình trong `.env.local` và `.env.example` tại root. Chỉ kiểm tên khóa, không đọc/log giá trị. Chưa có test meeting/host được cấp và chưa xác minh quyền tài khoản. |
| S1 — Cuộc họp ngoài account | NOT TESTED | Chỉ chạy nếu app có review và quyền phù hợp, host/account thử được đồng ý. Luồng này không dùng để suy ra tính khả thi của PoC nội bộ. |
| S2 — Tham chiếu room, JWT, ZAK, host/join | BLOCKED | Thiếu cấu hình test ở S1. Kiểm role 1 + ZAK, role 0, JWT hết hạn/không đúng room và link tham gia trước khi chốt contract. |
| S2 — REST tạo room | DOCUMENTED ONLY | Phân tích endpoint và quyền OAuth. Chỉ thử nếu cần chọn B và được duyệt. |
| S3 — Cài SDK với baseline frontend | FAILED | Trong scratch cô lập, `npm install --ignore-scripts --strict-peer-deps --no-audit --no-fund` trả exit 1 / ERESOLVE. React/React DOM 19.3.1 trong sản phẩm không đáp ứng peer 18.3.1 của SDK 6.10.5. Cần thử phương án được hỗ trợ trước khi khóa tích hợp. |
| S3 — Build chẩn đoán với peer SDK | VERIFIED | Trong scratch dùng React/React DOM 18.3.1, cùng Node/TS/Vite/plugin với baseline, strict install, `tsc --noEmit` và `vite build` đều exit 0. Fixture import `@zoom/meetingsdk/embedded` và gọi `createClient`. Build báo chunk JS khoảng 3,54 MB, gzip 1,04 MB. Đây là chẩn đoán trên stack riêng. |
| S3 — Browser smoke chẩn đoán | VERIFIED | Chrome headless 158.0.8127.108 tải bundle qua loopback, `ZoomMtgEmbedded.createClient()` tạo client có phương thức join và React render fixture synthetic, không có page error. Chưa gọi SDK init/join và chưa xác minh media hoặc Component View đã kết nối. |
| S3 — Camera/mic/video, chia sẻ, responsive, join/leave và cleanup | BLOCKED | Cần meeting thử và hai phiên trình duyệt có thiết bị. Chạy các bước PoC bên dưới. |
| S3 — Mobile và Meeting Link fallback | NOT TESTED | Kiểm mở cùng meeting và quay lại workspace trên cấu hình fallback được chọn. |
| S4 — HTTPS, revocation, participant removal, bảo vệ link/backend | NOT TESTED | Chạy trong PoC với quyền và room thử, ghi hành vi người đã tham gia và thời gian credential/link còn hữu dụng. Kiểm tra lưu lượng/log không có dữ liệu ca hoặc secret. |

## Chuẩn bị tài khoản và chạy PoC

1. Dùng tài khoản Zoom thử hiện có. Account owner/admin kiểm license của host và quyền SDK View/Edit, tạo General app nội bộ thử hoặc dùng app dev phù hợp, bật Meeting SDK. Kiểm activation, account ownership và app review trong portal. Tạo meeting tên tổng hợp, tắt recording, bật quyền vào phòng theo cấu hình thử và bố trí host/participant. Dùng meeting cùng tài khoản đầu tiên.
2. Lấy development Client ID/Secret từ Marketplace, đặt ở bộ cấu hình bí mật của tiến trình backend scratch hoặc secret store cục bộ ngoài Git. Ví dụ tên khóa `ZOOM_SDK_CLIENT_ID`, `ZOOM_SDK_CLIENT_SECRET`. Host tự đăng nhập/ủy quyền qua luồng Zoom phù hợp để kiểm lấy ZAK, xác định app type/scope và quyền lấy token trước khi cấp. Không gửi secret, ZAK, link thật hoặc passcode vào chat. Chỉ cần xác nhận rằng cấu hình thử đã sẵn sàng.
3. Tạo scratch tách checkout production với đúng version Node/npm, React/React DOM/TS/Vite/plugin của baseline. Pin SDK 6.10.5. Kiểm cài strict trước. Peer React/React DOM 18.3.1 xung đột baseline 19.3.1. Dùng scratch với React 18.3.1 để chẩn đoán riêng SDK. Mọi phương án dùng React 19, cô lập React 18, đổi SDK hoặc thay baseline cần bằng chứng tương thích và review trước khi chốt production. Dựng một trang có hai vùng dữ liệu synthetic/meeting, import `@zoom/meetingsdk/embedded`, dùng `ZoomMtgEmbedded` và một endpoint ký tạm có guard thử. Chạy typecheck/build trước, rồi mount trình duyệt qua HTTPS origin thử được chấp thuận. Ghi phiên bản trình duyệt, SDK, OS, thiết bị và cấu hình điều phối media.
4. Host thử mở phòng nhúng và một bác sĩ thử tham gia ở phiên riêng. Kiểm bật/tắt quyền mic/camera, hình/âm thanh hai chiều, chia sẻ tab synthetic, resize và chuyển ca. Kiểm join lỗi, từ chối quyền thiết bị, leave, unmount và rejoin. Sau cleanup, xem camera/mic indicator, event listeners, DOM hoặc kết nối còn sót theo API SDK đã chọn. Kiểm Meeting Link khi giả lập nhúng lỗi và trên thiết bị mobile.
5. Kiểm yêu cầu cấp lại sau revoke, phiên hết hạn, đổi ca và giả role. So sánh với link/credential cũ và participant đã ở trong Zoom, thử host remove theo policy room. Telemedicine chặn cấp tiếp theo sau revoke, còn link đã sao chép và người đã tham gia chịu quyền/cấu hình của Zoom. Không công bố khả năng ngắt từ xa nếu chưa chứng minh. Chỉ ghi kết quả đã khử dữ liệu ở evidence.
6. Gate đạt khi S1 nội bộ xác định đủ điều kiện, S2 host và participant join đúng vai trò, S3 đạt chức năng desktop và fallback đã chốt, S4 chứng minh guard và ghi giới hạn thực tế. Mọi lỗi blocker được dẫn đến thiết kế tạm thời hoặc phương án xin duyệt. Chỉ sau live test và chốt decision mới khóa SDK và contract Zoom.

## Giải quyết peer dependency và chuẩn bị live — 2026-12-07

### Phương án React

| Phương án | Kết luận | Bằng chứng |
| --- | --- | --- |
| A. SDK khai báo React 19 | DOCUMENTED ONLY | Đối chiếu metadata npm dòng 6.x và các dist-tag npm hiện có (latest 6.10.5, rc, beta, zfg). Các bản 6.0–6.2 khai báo React/React DOM 18.2.0, các bản 6.5–6.10.5 khai báo 18.3.1. Tài liệu hướng dẫn dùng React 18 cho SDK ESM. Không tìm thấy bản chính thức hỗ trợ React 19 trong dòng được kiểm tra. |
| B. React 18 riêng trong cùng document | NOT TESTED | Một bundle có thể giải quyết peer dependency ở tầng build, nhưng cấu trúc dùng chung document vẫn cần chứng minh tách React runtime, DOM/portal và CSS của SDK. Không chọn cách này cho PoC. |
| C. React 18 riêng trong iframe | VERIFIED (scratch) | Hai thư mục npm/bundle và hai origin loopback. React 19.3.1 ở host, React 18.3.1 và SDK 6.10.5 ở child. Browser isolation cung cấp riêng document/runtime/CSS mà không cần framework microfrontend. Đây là phương án đã chứng minh ở mức compatibility trước khi candidate React 18 nhúng trực tiếp được chọn cho live Spike. |
| D. Hạ React toàn ứng dụng | NOT TESTED | Không cần để giải quyết peer dependency ở mức scratch. Có tác động trên toàn frontend và cần phê duyệt nếu sau này phải cân nhắc. |

[Npm](https://www.npmjs.com/package/@zoom/meetingsdk?activeTab=versions) · [Zoom SDK repository](https://github.com/zoom/meetingsdk-web) · [Zoom Web SDK notes](https://github.com/zoom/skills/blob/main/skills/meeting-sdk/web/SKILL.md) · [ESM setup](https://developers.zoom.us/docs/meeting-sdk/web/get-started/) · [Component View import](https://developers.zoom.us/docs/meeting-sdk/web/component-view/import-sdk/)

### Bằng chứng và phần còn mở

| Hạng mục | Trạng thái | Kết quả |
| --- | --- | --- |
| Dependency, typecheck và build | VERIFIED | Node 22.17.1/npm 10.9.2. Hai install strict độc lập, npm ls dedupe đúng phiên bản trong mỗi cây. TypeScript 5.9.3 và Vite 8.4.1 build cả hai bundle. Zoom tách thành chunk lazy khoảng 3,40 MB, gzip 0,99 MB. Giữ lockfile riêng cho mỗi app scratch. |
| Runtime và cleanup fixture | VERIFIED | Chrome headless 158.0.8127.108 hiển thị version React khác nhau, không có page error hay invalid hook call. Import SDK ESM và createClient thành công trong container riêng. Fake join, resize iframe, CSS khác biệt, đổi ca, dispose, remount và fallback giả đều qua smoke. Cleanup live của SDK/media vẫn cần kiểm. |
| Ranh giới và JWT cục bộ | VERIFIED | Mỗi phía giới hạn event.origin, event.source và schema. Smoke kiểm loại thông điệp sai origin/schema, kiểm frame-ancestors và khai báo quyền thiết bị, từ chối POST thiếu guard hoặc sai origin, URL không có token. Endpoint ký HS256 dùng role cố định server, chỉ host có ZAK, no-store. Khóa giả được đối chiếu HMAC và claims. Fallback chỉ trả HTTPS participant URL đúng meeting, bỏ query/fragment. |
| Account, room và host authorization | BLOCKED | Chưa có tài khoản/room test được cấu hình, SDK development credentials và ZAK host đã cấp. Marketplace/credential, giới hạn license, JWT và OAuth là thông tin DOCUMENTED ONLY cho tài khoản thực. |
| SDK init, host/participant join và media | BLOCKED | Cần hai browser context và Zoom meeting thật. Camera/mic, video/audio hai chiều, screen sharing, cleanup của SDK và khôi phục sau leave/rejoin chưa có bằng chứng live. |
| Desktop matrix, mobile fallback, revoke live | NOT TESTED | Chrome headless là môi trường thử ranh giới. S3/S4 live phải kiểm trình duyệt/OS được hỗ trợ, permissions, fallback trên mobile, hiệu lực credential/link cũ và giới hạn Zoom khi người dùng đã vào cuộc họp. |

### Handoff cho live Spike

Scratch nằm ngoài Git. README đi kèm PoC có hướng dẫn install/build/smoke, cách chạy backend loopback và cấu hình hai tiến trình. Dùng `.env.host.local` và `.env.participant.local` sao từ `.env.example`. Các biến bắt buộc cho live là `ZOOM_SPIKE_MODE`, `ZOOM_SPIKE_ROLE`, `ZOOM_SDK_CLIENT_ID`, `ZOOM_SDK_CLIENT_SECRET`, `ZOOM_SPIKE_MEETING_NUMBER`, `ZOOM_SPIKE_MEETING_PASSWORD`, `ZOOM_SPIKE_MEETING_LINK` và riêng host có `ZOOM_SPIKE_ZAK`. Hai tiến trình dùng cặp port khác nhau qua `ZOOM_SPIKE_HOST_PORT` và `ZOOM_SPIKE_FRAME_PORT`. Hai biến PEM tùy chọn là `ZOOM_SPIKE_TLS_KEY_FILE` và `ZOOM_SPIKE_TLS_CERT_FILE`.

Người có quyền Zoom cấu hình Development General app, bật Meeting SDK, kiểm quyền SDK/activation và domain allowlist, lấy credentials dev, tạo meeting nội bộ và ủy quyền lấy ZAK host. OAuth dùng để lấy ZAK theo scope được cấp, không cấp quyền tạo meeting REST cho PoC này. Người dùng đặt các giá trị trực tiếp trong file local của scratch. Agent có thể kiểm hình dạng cấu hình qua `node --env-file=.env.host.local server.mjs --check-config`, build và chạy smoke mà không in secret. Host và participant dùng hai context để tự xác nhận media hai chiều, chia sẻ tab tổng hợp, cleanup và fallback. Ghi kết quả theo S1–S4 sau khi thử.

Iframe PoC có Permissions Policy cho camera, microphone, display-capture và autoplay. Host dùng frame-src cố định, child dùng frame-ancestors đúng origin và hai phía kiểm nguồn tin nhắn. Child CSP cho PoC chỉ cố định embedding/base/object; CSP tài nguyên chặt hơn cần được thử cùng WebAssembly, worker và media Zoom trước khi khóa production. Dữ liệu ca chỉ ở host; cấu hình join trong bộ nhớ của hai vùng tin cậy, không qua URL/storage/log. Nhập trực tiếp trên Zoom nếu link fallback yêu cầu passcode. Chỉ bind loopback; cấu hình HTTPS localhost qua PEM tin cậy nếu cần. Không có camera/mic/screen sharing test thật hoặc bằng chứng phòng có thể chạy trên account cụ thể. [Iframe guidance](https://developers.zoom.us/blog/meeting-sdk-iframe/) · [Browser support](https://developers.zoom.us/docs/meeting-sdk/web/browser-support/) · [JWT](https://developers.zoom.us/docs/meeting-sdk/auth/) · [Host ZAK](https://developers.zoom.us/docs/meeting-sdk/auth/zak/)

**Kết luận** — Đã giải quyết compatibility ở mức PoC. S1–S4 live và quyết định production còn chờ tài khoản thử, credential và kết quả kiểm chứng. Dependency, lockfile và kiến trúc production giữ nguyên trong phiên Spike.

## Thử nghiệm hạ React 18.3.1 (Phương án D) — 2026-12-07

Thực hiện theo phê duyệt thử nghiệm downgrade trên bản sao cô lập ngoài workspace chính (`frontend-react18` trong thư mục scratch), giữ nguyên `frontend/package.json`, `frontend/package-lock.json` và toàn bộ mã nguồn production tại commit `7193d6433359431c00a3e7caa4eaafdb7fb48cec` (tree `ae228b04a79afd5447e74221128b551b211c1c5f`).

### Ma trận tương thích dependency

| Package | Production (React 19) | Thử nghiệm (React 18) | Peer / Khả năng tương thích | Trạng thái |
| --- | --- | --- | --- | --- |
| `react` / `react-dom` | `19.3.1` | `18.3.1` (pinned) | Khớp `peerDependencies` của `@zoom/meetingsdk@6.10.5` | VERIFIED |
| `@types/react` / `@types/react-dom` | `19.3.3` / `19.3.0` | `18.3.32` / `18.3.7` (`^18.3.0`) | Kiểu React 18 tương thích TypeScript `5.9.3` | VERIFIED |
| `react-router` | `7.18.7` | `7.18.7` | `react >=18`, `react-dom >=18`, `@types/react >=18` | VERIFIED |
| `@testing-library/react` | `16.3.3` | `16.3.3` | `react ^18.0.0 \|\| ^19.0.0`, `react-dom ^18.0.0 \|\| ^19.0.0` | VERIFIED |
| `@testing-library/jest-dom` | `6.9.1` | `6.9.1` | Không ràng buộc React peer | VERIFIED |
| `@vitejs/plugin-react` | `6.3.1` | `6.3.1` | Vite `^8.0.0`; tương thích JSX transform React 18 | VERIFIED |
| `vite` / `vitest` | `8.4.1` / `5.1.2` | `8.4.1` / `5.1.2` | Không ràng buộc React peer | VERIFIED |
| `eslint-plugin-react-hooks` | `7.1.1` | `7.1.1` | `eslint ^3..^10` | VERIFIED |
| `eslint-plugin-react-refresh` | `0.5.8` | `0.5.8` | `eslint >=9` | VERIFIED |
| `pdfjs-dist` | `6.5.438` | `6.5.438` | Không phụ thuộc React | VERIFIED |
| `@playwright/test` | `1.65.2` | `1.65.2` | Không phụ thuộc React | VERIFIED |
| `typescript` | `5.9.3` | `5.9.3` | Strict mode `tsc --noEmit` PASS | VERIFIED |
| `@zoom/meetingsdk` | Chưa cài | `6.10.5` | `react: "18.3.1"`, `react-dom: "18.3.1"`, `redux: "4.2.1"`, `react-redux: "8.1.3"`, `redux-thunk: "2.4.2"`, `lodash: "^4.18.1"`, Node `>=18` | VERIFIED |

`npm ls react react-dom @zoom/meetingsdk` xác nhận toàn bộ cây phụ thuộc (`@testing-library/react`, `react-router`, `@zoom/meetingsdk`, `react-redux`, `use-sync-external-store`) đều dedupe về một bản `react@18.3.1` và `react-dom@18.3.1` duy nhất; không dùng `--force`, `--legacy-peer-deps` hay `overrides`.

### Kiểm tra API đặc thù React 19 trong source code

Quét toàn bộ `frontend/src/**/*.{ts,tsx}` cho thấy **0** lần sử dụng `use()`, `useActionState`, `useOptimistic`, `useFormStatus`, ref-as-prop, Context provider shorthand (`<Context value={...}>`), hay ref callback cleanup function. Toàn bộ codebase dùng `createRoot`, `StrictMode`, `useRef<T | null>(null)` / `useRef(initial)`, và `AuthContext.Provider`. Không cần sửa bất kỳ dòng code production nào để chạy trên React 18.3.1.

### Đề xuất diff hạ cấp (chưa áp dụng vào production)

```diff
--- a/frontend/package.json
+++ b/frontend/package.json
@@ -14,9 +14,10 @@
     "test:e2e": "playwright test"
   },
   "dependencies": {
+    "@zoom/meetingsdk": "^6.10.5",
     "pdfjs-dist": "6.5.438",
-    "react": "^19.2.0",
-    "react-dom": "^19.2.0",
+    "react": "18.3.1",
+    "react-dom": "18.3.1",
     "react-router": "7.18.7"
   },
   "devDependencies": {
@@ -25,8 +26,8 @@
     "@testing-library/jest-dom": "^6.6.0",
     "@testing-library/react": "^16.3.0",
     "@types/node": "^22.12.0",
-    "@types/react": "^19.2.0",
-    "@types/react-dom": "^19.2.0",
+    "@types/react": "^18.3.0",
+    "@types/react-dom": "^18.3.0",
     "@vitejs/plugin-react": "^6.0.0",
     "eslint": "^10.16.0",
     "eslint-plugin-react-hooks": "^7.0.0",
```

Bản patch đầy đủ và `package-lock.json` ứng viên được lưu ngoài workspace chính tại thư mục scratch của phiên Spike.

### Kết quả kiểm thử hồi quy và tích hợp Zoom SDK 6.10.5

Môi trường test cô lập: Node `v22.17.1`, npm `10.9.2`, PostgreSQL `17.12` (`telemedicine_spike_e2e`), Alembic `0006_report_audit (head)`, FastAPI cổng `18000`, Vite cổng `15173`, thông tin đăng nhập tổng hợp và thư mục lưu trữ tạm riêng.

| Giai đoạn | Lệnh / Phạm vi | Kết quả |
| --- | --- | --- |
| React 18 (trước SDK) | `npm ci --no-audit --no-fund`, `typecheck`, `lint`, `format:check`, `build` | PASS (`index` 782.49 kB / gzip 232.43 kB, `index.css` 29.88 kB) |
| React 18 (trước SDK) | `npm run test` (Vitest) | PASS — **15/15 files, 106/106 tests** (52.41s) |
| React 18 (trước SDK) | Playwright E2E full real-stack (Feature 001–005) | PASS — **12/12 online + 1/1 backend-stopped = 13/13** |
| React 18 + `@zoom/meetingsdk@6.10.5` | `npm install @zoom/meetingsdk@6.10.5 --strict-peer-deps`, `npm ci`, `npm ls` | PASS — 0 invalid peer deps, 0 runtime duplication |
| React 18 + `@zoom/meetingsdk@6.10.5` | `typecheck`, `lint`, `format:check`, `build` (với lazy route fixture) | PASS — `ZoomConsultationSpikeFixture` 2.53 kB (gzip 1.36 kB), chunk `component-view.es.min` 3,396.10 kB (gzip 990.17 kB), `index.js` 784.59 kB (gzip 233.41 kB) |
| React 18 + `@zoom/meetingsdk@6.10.5` | Playwright smoke `zoom-spike.spec.ts` dưới `<StrictMode>` | PASS — **1/1** (import ESM, `createClient()`, `init()`, resize `1280x800` / `960x700` / `390x844` không tràn ngang, unmount + `destroyClient()`, remount; 0 `pageerror` / React hook error) |
| Ứng viên cuối (React 18 + SDK + Fixture) | `npm run test` (Full Vitest) | PASS — **15/15 files, 106/106 tests** (59.35s) |
| Ứng viên cuối (React 18 + SDK + Fixture) | Playwright E2E full real-stack + `zoom-spike` | PASS — **13/13 online + 1/1 backend-stopped = 14/14** |

### Bảo mật, Bundle Impact và Giới hạn còn lại

- **Bảo mật (`npm audit`):** `npm audit --omit=dev` và `npm audit` trên cây React 18 + `@zoom/meetingsdk@6.10.5` đều báo **0 vulnerabilities**.
- **Bundle Impact:** Dùng `React.lazy` / dynamic `import('@zoom/meetingsdk/embedded')` tách hoàn toàn `component-view.es.min` (~3.40 MB raw / ~990 kB gzip) thành chunk tải theo nhu cầu; bundle khởi động ban đầu chỉ tăng ~2.10 kB raw (+0.98 kB gzip).
- **Giới hạn còn lại:** Chưa kiểm thử live meeting thật (S1–S4: SDK JWT, ZAK host, role 1/role 0, camera/mic/video hai chiều, chia sẻ màn hình, leave/rejoin khi đang ở trong phòng, mobile fallback) do chưa cấu hình Zoom Marketplace General App credentials và test meeting trong môi trường hiện tại.

### Khuyến nghị

**CONDITIONAL ADOPT (PASS — REACT 18 DOWNGRADE CANDIDATE VERIFIED, PENDING LIVE ZOOM AND USER APPROVAL).** Hạ React từ `19.3.1` xuống `18.3.1` khả thi hoàn toàn với 0 lỗi tương thích, 0 sửa đổi logic production, và cho phép tích hợp trực tiếp `ZoomMtgEmbedded` Component View trong một React runtime duy nhất (không cần iframe hay React boundary riêng). Áp dụng chính thức vào `frontend/package.json` chỉ sau khi hoàn tất live Zoom test (S1–S4) và có phê duyệt cuối của người dùng.

## Live Spike trực tiếp trên React 18 candidate — 2026-12-07

**Nguồn ứng viên** — Tìm thấy candidate tại `C:/Users/Admin/.gemini/antigravity/brain/d93de503-034a-46bd-a91c-b607a55ce10c/scratch/frontend-react18`. Tái sử dụng source candidate, lockfile, patch và route fixture. Bản sao scratch ghim `react`/`react-dom` 18.3.1, `@types/react` 18.3.32, `@types/react-dom` 18.3.7, `@zoom/meetingsdk` 6.10.5. Kết quả Vitest 106/106, Playwright 14/14, checks/build và audit là bằng chứng candidate trước phiên này. Real-stack E2E dùng PostgreSQL 17.12, chưa xác nhận baseline 17.9. Khi duyệt áp dụng dependency chính thức, chạy lại Required CI với PostgreSQL ghim 17.9.

**Môi trường live** — Trong scratch, route `/spike/zoom-consultation` nhúng Component View trực tiếp trong một React runtime dưới StrictMode. Dùng ca tổng hợp, một tiến trình Node loopback cho mỗi role và meeting có sẵn cùng Zoom account. Server tạo JWT HS256 với role cố định, cấp ZAK chỉ cho host, kiểm nguồn POST, không đưa SDK secret vào response. Hai tệp `.env.host.local`, `.env.participant.local` lấy mẫu từ `.env.example`. Dùng các biến `ZOOM_SPIKE_MODE`, `ZOOM_SPIKE_ROLE`, `ZOOM_SPIKE_HOST_PORT`, `ZOOM_SDK_CLIENT_ID`, `ZOOM_SDK_CLIENT_SECRET`, `ZOOM_SPIKE_MEETING_NUMBER`, `ZOOM_SPIKE_MEETING_PASSWORD`, `ZOOM_SPIKE_MEETING_LINK`, `ZOOM_SPIKE_ZAK` (host) và tùy chọn cặp PEM `ZOOM_SPIKE_TLS_KEY_FILE` / `ZOOM_SPIKE_TLS_CERT_FILE`. README scratch có lệnh build, fake smoke, cấu hình và chạy hai tiến trình.

### Checkpoints cho người dùng và Agent

1. Người có quyền Zoom mở Marketplace → Develop → Build App, dùng General app Development, bật Features → Embed → Meeting SDK. Kiểm SDK View/Edit, app activation/local test và allowlist nếu được yêu cầu. SDK origin trực tiếp là localhost port 4173 và 4175 với scheme đúng cấu hình. Ảnh checkpoint chỉ cần phần toggle/tab development, che Client ID/Secret. [Get credentials](https://developers.zoom.us/docs/meeting-sdk/get-credentials/)
2. Host tạo meeting thử trong cùng Zoom account, kiểm account/license và policy participant. Dùng phòng thử được phép vào bằng role 0 mà không yêu cầu đăng ký hoặc xác thực bổ sung. Khi gửi ảnh hỗ trợ, che số meeting, passcode, link và định danh tài khoản. Chưa có bằng chứng cần mua license.
3. Host cấp quyền OAuth cho luồng đọc ZAK đã được phê duyệt. Ví dụ endpoint `GET /v2/users/me/token?type=zak` với scope `user:read:token`. SDK JWT ký bằng SDK Client Secret để vào đúng meeting/role. ZAK đại diện người dùng Zoom khi host start. REST OAuth access token dùng cho API lấy ZAK, không truyền vào SDK join. Không cấp quyền tạo room qua REST cho scratch. [Zoom authorization](https://developers.zoom.us/docs/meeting-sdk/auth/) · [ZAK](https://developers.zoom.us/docs/meeting-sdk/auth/zak/) · [Scopes](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/)
4. Người dùng nhập giá trị vào tệp local. Agent chạy `node --env-file=.env.host.local server.mjs --check-config` và tương tự cho participant, sau đó khởi động nếu shape hợp lệ. Lệnh kiểm chỉ báo tên biến thiếu hoặc sai định dạng. Để kiểm live, host dùng role 1 + ZAK rồi participant dùng role 0, trong hai browser context. Không đưa ảnh chứa secret, tokens hoặc join URL vào chat.
5. Ghi riêng từng kết quả dưới đây với môi trường, ngày, vai trò, bước và bằng chứng đã che dữ liệu. Bật camera/mic và chia sẻ một tab tổng hợp. Dừng recording ngoài phạm vi test. Dừng tiến trình bằng Ctrl+C sau khi rời phòng.

| Gate | Việc phải kiểm trên room thật | Trạng thái |
| --- | --- | --- |
| S1 | Development credentials được Zoom chấp nhận, host ZAK đúng tài khoản, participant role 0, không lộ secret hoặc nâng role từ client. | BLOCKED — thiếu cấu hình Zoom thật |
| S2 | Host start, participant join, waiting room nếu áp dụng, leave/rejoin, Meeting Link cùng phòng. | BLOCKED — chưa có phòng thử và phiên live |
| S3 | Camera/mic, hai chiều audio/video, screen sharing, layout, browser desktop, hạn chế mobile và fallback. | NOT TESTED live |
| S4 | StrictMode, unmount và đổi ca/tab trong phiên, release thiết bị, mạng lỗi và phục hồi, hết hạn JWT/ZAK, revoke yêu cầu mới và ghi rõ hành vi participant đã join. | NOT TESTED live |

**Khuyến nghị** — Ưu tiên candidate React 18.3.1 với SDK pin 6.10.5 cho S1–S4. Chờ bằng chứng live, người dùng duyệt dependency và Required CI trên PostgreSQL 17.9 trước áp dụng production.

**Đã kiểm chứng trong phiên chuẩn bị** — Scratch cài strict từ lockfile, TypeScript và Vite build đạt. Chrome headless qua SDK init trực tiếp, nhận cấu hình fake, đổi ca, unmount/remount và fallback giả dưới candidate. Endpoint thử qua chữ ký HMAC, claims host/participant, ZAK chỉ cho host, no-store, từ chối origin không hợp lệ và fallback URL không mang passcode. Đây là bằng chứng local/fixture. S1–S4 live vẫn cần credentials, room và thao tác người dùng. Không chạy lại 106 Vitest, 14 Playwright hay full Backend pytest.

**Verdict** — READY — LIVE ZOOM SPIKE ENVIRONMENT PREPARED, USER SETUP REQUIRED.

### Host OAuth local — bổ sung callback

Scratch bổ sung Authorization Code + PKCE dùng Public Client OAuth Development, callback và exact allow-list `http://127.0.0.1:4173/oauth/zoom/callback`. Đăng nhập đồng ý qua trang `http://127.0.0.1:4173/oauth/zoom`. Nếu chạy confidential mode có PEM localhost tin cậy, callback tương ứng là `https://localhost:4173/oauth/zoom/callback`. Endpoint dùng state một lần, PKCE S256, cookie phiên HttpOnly/SameSite và gọi `GET /v2/users/me/zak` theo scope `user:read:zak`. Giữ ZAK trong RAM, giới hạn theo browser session, không ghi access token/refresh token/ZAK ra file. SDK role 1 chỉ được cấp cho phiên host đã có ZAK còn hiệu lực. Local consent và Zoom live S1 vẫn chờ người dùng chạy. [Zoom PKCE](https://developers.zoom.us/docs/integrations/PKCE/) · [Zoom scope reference](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/)

Kiểm chứng không credential thật: OAuth mock PASS cho hai mode, callback sai state/cookie bị chặn, authorization code không replay, ZAK hết hạn theo giờ kiểm thử. Chrome Component View và synthetic JWT smoke tiếp tục PASS sau khi thêm OAuth.


## Cập nhật bằng chứng live và điều kiện đóng Spike — 2026-12-07

Các bảng phía trên ghi từng phiên theo thời điểm chạy. Bảng dưới là trạng thái hiện tại. **USER CONFIRMED** là kết quả người dùng thực hiện trực tiếp trong phòng thật. **VERIFIED LIVE** là quan sát trực tiếp trên dịch vụ Zoom thật do Agent chạy. **VERIFIED AUTOMATED** là kiểm thử cục bộ hoặc dùng fixture. Các giới hạn từ tài liệu hoặc hạng mục chưa quan sát ghi **DOCUMENTED ONLY** hoặc **NOT TESTED**.

| Gate | Trạng thái | Bằng chứng và phần còn mở |
| --- | --- | --- |
| S1 — Consent, ký JWT, phân vai | USER CONFIRMED + VERIFIED LIVE + VERIFIED AUTOMATED | Người dùng xác nhận OAuth PKCE consent hoàn tất và host bắt đầu room. Chrome trên scratch đã tiếp cận trang Zoom sign-in thật HTTP 200 sau sửa Origin/CSP. Targeted smoke kiểm state, replay, browser binding, PKCE S256, TTL ZAK, HMAC, role do server cấp, từ chối origin sai và no-store. OAuth confidential, scope nhận diện account/host production và tenant ngoài account chưa chạy thật. |
| S2 — Lifecycle và fallback | USER CONFIRMED | Host start, participant join, rời rồi vào lại và Meeting Link mở đúng phòng đều được người dùng xác nhận. Không cần thực hiện lại các trường hợp này. Waiting room chỉ áp dụng khi phòng thử bật, chưa ghi bằng chứng riêng. |
| S3 — Media, layout | USER CONFIRMED + DOCUMENTED ONLY | Người dùng xác nhận camera/mic hai chiều và chia sẻ màn hình hoạt động. Quan sát live trước đó có horizontal overflow và Zoom panel vượt container, đưa vào tiêu chí Frontend trong Plan. Component View hướng desktop. Thiết bị của lượt fallback chưa ghi; kiểm mobile fallback mục tiêu khi nghiệm thu. |
| S4 — Cleanup và security | VERIFIED AUTOMATED + NOT TESTED LIVE | Chrome scratch xác minh SDK init, gỡ/remount và đổi ca trong fixture, chưa sử dụng camera/mic của một room thật. Người dùng xác nhận chưa kiểm đổi ca hoặc gỡ SDK giữa phiên. Giới hạn thu hồi credential đã cấp hoặc loại người đã join thuộc Zoom; chưa có bằng chứng live để cam kết. Không suy diễn từ trạng thái SDK UI sang release camera/mic. |

### Bằng chứng tái sử dụng và kiểm lại

- Candidate một runtime: React/DOM 18.3.1, types 18.3.32/18.3.7, Zoom SDK 6.10.5. Strict dependency install, static/build, Vitest **106/106**, Playwright **14/14** và SDK init/mount/unmount/remount smoke đạt theo hồ sơ candidate. npm audit báo 0 tại thời điểm thử nghiệm. E2E dùng **PostgreSQL 17.12**. Khi được duyệt áp dụng patch, chạy Required CI lại với **17.9** đúng baseline.
- Chạy lại targeted oauth-smoke, oauth-browser-smoke và smoke.mjs. Đạt mock OAuth PKCE/confidential, guard và ZAK expiry, Chrome local handoff, Component View fixture, đổi ca, unmount/remount và synthetic JWT. Không chạy lại full candidate suites, không chạy full Backend pytest.
- Handoff S4: trong cuộc họp thử kế tiếp, bật camera/mic, đổi ca hoặc gỡ SDK ngay khi đang họp, quan sát indicator của browser và từ participant xem host đã ngắt media hay rời. Sau đó kiểm thử mở lại SDK, ghi thao tác và kết quả đã che thông tin. Không cần làm lại phần host/participant join như một hạng mục nghiệm thu riêng. Nếu giới hạn quyền của Zoom chưa thể kiểm live, ghi rõ chỗ kiểm bằng adapter hoặc tài liệu tại lúc nghiệm thu. Chỉ dừng room và scratch processes khi không còn cần dùng.
- Khuyến nghị cuối về dependency là React/DOM 18.3.1 với types đúng bản và SDK pin 6.10.5. Dùng linked meeting nội bộ, backend ký JWT, Component View lazy-loaded và fallback Meeting Link. Patch dependency tách riêng, chờ người dùng duyệt. Bản production OAuth phải tái kiểm session/actor/room và nhận diện Zoom host, xem Plan/R7. Không xem scratch guard là production authentication.

**Verdict hiện tại** — Host/join và media/fallback đã xác nhận. Technical Spike chưa COMPLETE do chưa có bằng chứng cleanup live bắt buộc. Gate trước Tasks/Analyze vẫn đóng.


## Đóng Technical Spike — 2026-12-07

**S1–S4 — CLOSED trong phạm vi Spike đã thống nhất.** Người dùng đã duyệt React/React DOM 18.3.1, Zoom Meeting SDK 6.10.5 và Component View nhúng trực tiếp trong một runtime. Các trạng thái pending ở các mốc trước phản ánh thời điểm ghi.

| Gate | Bằng chứng đóng |
| --- | --- |
| S1 — Xác thực | **USER CONFIRMED LIVE** — Consent OAuth PKCE thành công, host mở được phòng. **VERIFIED AUTOMATED** — Ký SDK JWT bằng fixture, role do server đặt, participant không nhận ZAK, state/cookie chống replay, credential hết hạn. Chrome kiểm Origin đúng, handoff CSP và đến trang đăng nhập Zoom thật. |
| S2 — Lifecycle và fallback | **USER CONFIRMED LIVE** — Host start, participant join, rời/vào lại, Meeting Link mở đúng phòng. Waiting room chỉ áp dụng nếu được bật, chưa ghi nhận phép thử riêng. |
| S3 — Media và UI | **USER CONFIRMED LIVE** — Camera/mic hai chiều, chia sẻ màn hình. Panel tràn container và horizontal overflow là finding frontend cần sửa theo acceptance. Mobile dùng fallback theo giới hạn Component View, chưa có bằng chứng riêng theo thiết bị. |
| S4 — Cleanup | **USER CONFIRMED LIVE** — Đổi ca rời phòng cũ và giải phóng camera/mic. Gỡ SDK làm panel biến mất và giải phóng thiết bị. Participant không còn nhận media của host sau cleanup. Gắn lại SDK khởi tạo bình thường. **VERIFIED AUTOMATED** — Fixture kiểm StrictMode, SDK init/unmount/remount và các guard credential đã nêu. |

**Giới hạn bảo mật** — S4 chứng minh hành vi khi ứng dụng chủ động cleanup media. Sau khi đã cấp signature, ZAK hoặc Meeting Link, chặn phát tiếp từ Telemedicine chỉ kiểm soát yêu cầu mới; Zoom kiểm soát hiệu lực đã cấp và người đã vào phòng. Cưỡng chế thu hồi tức thì người đã join, waiting room theo policy và tình huống lỗi mạng khi live chưa kiểm riêng. Confidential OAuth trên HTTPS và đối chiếu identity scope production chưa được kiểm live. Không suy ra các kết quả này từ PKCE scratch.

**Baseline dependency** — Đã phê duyệt pin React/DOM 18.3.1, @types/react 18.3.32, @types/react-dom 18.3.7 và SDK 6.10.5. Patch dependency riêng. Bằng chứng candidate Vitest 106/106 và Playwright 14/14 trên PostgreSQL 17.12 giữ ở mức lịch sử. Gate áp dụng dùng full frontend regression mới trên PostgreSQL 17.9, Alembic 0006. Xem kết quả migration riêng trong Plan.

### Dependency migration — bằng chứng phiên áp dụng

Commit dependency riêng `3b51af95f742f80e8a46aaf2b03d9b4cc6eeac62`, tree `0b2027444943c9ef9f623d79182fb0dc611c916f`. Kiểm patch chỉ sửa hai manifest frontend và khớp byte với hai bản sao kiểm thử. `npm ci --strict-peer-deps` và `npm ls` đạt, chỉ một React runtime 18.3.1. Typecheck, ESLint, Prettier, Vite production build và Vitest 15 files / 106 tests đạt trên bản sao nguyên trạng. Không thêm fixture Spike vào production.

Image AMD64 của digest pin lỗi lớp Docker cục bộ. Đã tải lại parent OCI index và thử cả child manifest AMD64 `sha256:3a69b9de644363f30110fbaa78b9e3298ce71bb1aa9124c0b0ceb0a2602c3283`; cả hai vẫn lỗi `/lib/x86_64-linux-gnu/libc.so.6: invalid ELF header`. Không xóa Docker cache hoặc dừng service để sửa image. Regression real-stack dùng biến thể Linux ARM64 `sha256:ad336eb48dd8acc9fbe1e788ea3f24d566032f62f3a9bda3c0ec59f9299397c1` từ cùng OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`. PostgreSQL báo 17.9 và Alembic `0006_report_audit (head)`. Harness riêng dùng port DB 25432, FastAPI 28000 và Vite 25173, synthetic credentials, storage riêng và chỉ đổi các địa chỉ/cổng tương ứng trên bản sao E2E. Required hosted CI vẫn cần chạy ở mốc nghiệm thu.

### Full Frontend regression trên dependency revision — trạng thái hiện tại

`npm ci --strict-peer-deps`, `npm ls`, typecheck, ESLint, Prettier, production build và Full Vitest **15 files / 106 tests** đạt trên bản sao ứng viên chính thức. PostgreSQL 17.9 pinned và Alembic head xác nhận trong isolated real-stack runner. Full Playwright online chạy **9/12 PASS, 3 FAIL** ở lượt đầu; offline readiness **1/1 PASS**. Lượt tái kiểm với expect timeout 20 giây riêng scratch vẫn **9/12 PASS, 3 FAIL**, offline readiness chưa hoàn thành do online suite fail.

Các lỗi cuối xảy ra ở E2E Feature 002 audit/user lifecycle, Feature 003 authorization revocation và Feature 004 X-ray case workflow; 9/12 online tests đạt. Backend log cho một số hành động tương ứng có request thành công, nhưng browser không đạt trạng thái UI mong đợi trong tổng test timeout 90–120 giây. Phép thử chạy trên Linux ARM64 PostgreSQL qua emulation vì lớp Docker AMD64 cục bộ bị hỏng. Do đó đây **không phải PASS** cho migration regression và cũng chưa đủ bằng chứng để kết luận lỗi do dependency hay do runner/emulation. Offline backend-stopped readiness đạt **1/1**. Test source production đã giữ nguyên sau khi thử các wait điều chỉnh tạm thời; không giảm assertion và không đổi app code.

**Gate trước Tasks — PASS (Hosted Linux x64 CI).** Full regression trên GitHub Actions `ubuntu-24.04` (Run `47820272978`, PR #24, PR head SHA `3b51af95f742f80e8a46aaf2b03d9b4cc6eeac62`, tree `0b2027444943c9ef9f623d79182fb0dc611c916f`) với PostgreSQL 17.9 pinned (`postgres:17.9-bookworm@sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`), Alembic `0006_report_audit (head)`, Node `v22.17.1` / npm `10.9.2`: Backend Ruff + storage + **777/777 pytest PASS**, Frontend `npm ci` + lint + format + typecheck + build + **106/106 Vitest PASS**, Playwright E2E **12/12 online + 1/1 offline readiness = 13/13 PASS**. Ba lỗi timeout trước đó chỉ quan sát thấy khi chạy cục bộ qua PostgreSQL ARM64 emulation (không đủ bằng chứng kết luận nguyên nhân cục bộ). Gate trước Tasks đã đóng; đủ điều kiện lập `tasks.md` và chạy Analyze.
