import http from 'k6/http';
import { check, sleep } from 'k6';

const baseUrl = __ENV.BASE_URL || 'http://localhost:8080';
const latitude = __ENV.LATITUDE || '14.1667';
const longitude = __ENV.LONGITUDE || '109.0000';
const start = __ENV.START || '2026-11-09T00:00:00+07:00';
const end = __ENV.END || '2026-11-12T00:00:00+07:00';

export const options = {
  scenarios: {
    weather_read: {
      executor: 'ramping-arrival-rate',
      startRate: Number(__ENV.START_RPS || 5),
      timeUnit: '1s',
      preAllocatedVUs: Number(__ENV.PREALLOCATED_VUS || 50),
      maxVUs: Number(__ENV.MAX_VUS || 200),
      stages: [
        { duration: __ENV.RAMP_DURATION || '30s', target: Number(__ENV.TARGET_RPS || 50) },
        { duration: __ENV.HOLD_DURATION || '2m', target: Number(__ENV.TARGET_RPS || 50) },
        { duration: '15s', target: 0 },
      ],
      exec: 'weatherRead',
    },
    chat_admission: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.CHAT_GATE_RPS || 1),
      timeUnit: '1s',
      duration: __ENV.CHAT_GATE_DURATION || '30s',
      preAllocatedVUs: 5,
      maxVUs: 20,
      exec: 'chatAdmission',
      startTime: '5s',
    },
  },
  thresholds: {
    'http_req_failed{scenario:weather_read}': ['rate<0.01'],
    'http_req_duration{scenario:weather_read}': ['p(95)<500', 'p(99)<1000'],
    'checks{scenario:weather_read}': ['rate>0.99'],
    // The admission scenario intentionally accepts 429 as a correct overload
    // response. It uses an incomplete request and therefore never calls an LLM.
    'checks{scenario:chat_admission}': ['rate>0.99'],
  },
  userAgent: 'AgroWeather-k6/1.0',
};

export function weatherRead() {
  const query = [
    `latitude=${encodeURIComponent(latitude)}`,
    `longitude=${encodeURIComponent(longitude)}`,
    `start=${encodeURIComponent(start)}`,
    `end=${encodeURIComponent(end)}`,
    'hours=72',
  ].join('&');
  const response = http.get(`${baseUrl}/api/weather/overview?${query}`, {
    tags: { endpoint: 'weather_overview' },
  });
  check(response, {
    'weather returned 200': (value) => value.status === 200,
    'weather has request id': (value) => Boolean(value.headers['X-Request-Id']),
    'weather contract exists': (value) => {
      try {
        const body = value.json();
        return Boolean(body.mos && body.hourly && body.resolution);
      } catch (_) {
        return false;
      }
    },
  });
  sleep(Math.random() * 0.2);
}

export function chatAdmission() {
  const response = http.post(
    `${baseUrl}/api/chat`,
    JSON.stringify({ question: 'Kiểm tra admission control, không gọi mô hình.' }),
    { headers: { 'Content-Type': 'application/json' }, tags: { endpoint: 'chat_admission' } },
  );
  check(response, {
    'chat admitted or shed safely': (value) => [200, 429].includes(value.status),
    'overload includes retry-after': (value) => value.status !== 429 || Boolean(value.headers['Retry-After']),
  });
}
