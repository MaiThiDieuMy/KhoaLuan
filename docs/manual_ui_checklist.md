# Manual browser verification

The data services, API paths, weather worker, RAG retrieval, Gemini response,
conversation history and trace have already been exercised through real HTTP
requests. This checklist is the remaining visual/browser confirmation. Do not
enter an API key, database password or admin key in a screenshot.

Start at `http://localhost:8080`. Keep Docker running while testing.

## 0. Public product page

Open `/` while signed out. Confirm this is a public introduction page, not a
redirect to a dashboard or login form. The two calls to action must open
`/login?mode=register`; **Đăng nhập** must open `/login`; the three-step
flow must describe choosing a location, seeing the forecast, and asking in
context without claiming unimplemented capabilities.

## 1. Customer account and saved garden location

Open `/login`, choose **Tạo tài khoản**, enter a name, email and password, then
check that **Vị trí hiện tại của bạn** is the primary registration action. Allow
browser location access and verify the selected location appears; alternatively
search/select a garden address. Do not enter an address and submit a second test
account: `/weather` must label the `14.0000°N, 109.0000°E` Bình
Định forecast-grid point as the default rather than as the user’s garden.

For the account with a selected address, sign out, sign in again, and confirm
that the location label, Google Maps pin, and first Weather request use the
same saved coordinate. Open **Thiết lập**, select a different address, choose
**Lưu vị trí và cập nhật forecast**, then sign out/in once more. The new
coordinate must persist and drive the dashboard. The customer navigation must
not expose `/admin`.

## 2. Admin account

Open `/admin/login`. A customer email/password must not authenticate there.
Use only the configured admin login, then confirm the operations sidebar is
visible and no customer garden address is displayed.

## 3. Chat: complete path

On **Hỏi đáp chăm sóc rau**, enter:

- Crop: `Ngò`
- Crop age: `10`
- Location: enter `Quy Nhơn, Bình Định`, select a returned result
- Question: `Cây ngò 10 ngày tuổi, trong 3 ngày tới cần theo dõi gì? Chỉ nêu thông tin có nguồn.`

Select **Gửi câu hỏi**. The button must show the loading state while the
Free-tier Gemini request is running. A successful result shows an answer,
an available weather panel, and one or more source cards. Each source card
must include the original URL for the ngò rí document. Send one screenshot of
this result.

The first answer after restarting the backend can take longer because the
embedding model is loaded into memory. Do not refresh the page while the
loading state is visible.

## 4. Weather page

Open **Weather intelligence**. A one-page source-labelled dashboard must be
visible immediately with a read-only quick view; there is no **Xem dashboard**
gate. Select **Thiết lập** to search for `Quy Nhơn, Bình Định`, set a crop and
age, and set a future start/end in local Vietnam time. Select **Áp dụng thay
đổi**; the existing dashboard must refresh in place rather than disappear or
be replaced with fabricated zero values when either source is unavailable.

The first view must be farmer-first: a compact location/action bar and a clear
operations-card grid for crop profile, forecast condition, an interactive
Google Maps coordinate view, hourly selection, daily forecast cards, and
plain-language garden checks. The map must use the selected coordinate and
must not claim an illustrative shape or study geometry as a farm boundary.
Charts and RAW/MOS inspection are available only under **Biểu đồ kỹ thuật và
dữ liệu MOS** so they do not dominate normal use.

Check all of the following before taking screenshots:

- Use the **3 ngày**, **7 ngày** and **15 ngày** controls. The forecast-hourly
  source must never be stretched beyond its coverage; the 15-day view may show
  MOS-only days with a limitation.
- Hover a time point in an hourly chart and confirm the synchronized chart
  cursor/tooltip follows it. Click one point and confirm the selected six-hour
  window, analysis table and dashed chart marker update together.
- Confirm temperature, RH/VPD, rain, wind, radiation and ET0 use separate
  charts/axes where units differ (RH and VPD use their own left/right axes).
  Rain must not be presented as an unvalidated probability.
- Expand **Chi tiết kỹ thuật MOS** and confirm RAW/MOS are distinct, timestamps
  retain six-hour resolution, and quality flags/accumulation intervals are
  visible only in this operator detail.
- Confirm crop-impact cards say data is insufficient when soil moisture or
  reviewed crop-stage thresholds are absent; they must not prescribe a water
  volume or label an arbitrary risk level.
- In **Trợ lý nông nghiệp**, send a short question and confirm the persistent
  **Câu trả lời** panel visibly changes from its empty state to loading and then
  answer/error. If the backend is available, inspect the returned period and
  sources; the chat must not expose
  a secret or accept browser-supplied Weather values as evidence.

Send a desktop screenshot with the assistant visible and a mobile-width
screenshot showing vertically stacked cards. There must be no network/CORS
error.

## 5. Sources and history

Open **Documents**. Confirm that the table loads and the advisory ngò rí
record has its source URL. Then open **Conversations**, choose the newest
conversation and confirm both `user` and `assistant` messages appear. Send a
screenshot of each page.

## 6. Browser/network check

With browser developer tools open, reload each route below. There must be no
red failed request, `404`, or CORS error for the application requests:

- `/`
- `/login`
- `/weather`
- `/admin/login`
- `/admin`

The **Admin** page is only a manual upload fallback. Do not put its admin key
or any secret in a screenshot and do not upload a replacement forecast for
this check.

If a page fails, send one screenshot showing the browser URL, visible error
message, and Network/Console error. That is enough to reproduce and fix it.
