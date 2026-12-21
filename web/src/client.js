export async function request(
  path,
  body,
  method = body ? "POST" : "GET",
  signal,
) {
  const token = sessionStorage.getItem("twiggy-token");
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const response = await fetch("/api/" + path, {
    method,
    headers,
    body: body && JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    if (response.status === 401 && !path.startsWith("auth/")) {
      sessionStorage.removeItem("twiggy-token");
      sessionStorage.removeItem("twiggy-user");
    }
    throw Error(
      error.message ||
        error.detail ||
        "Unable to reach Twiggy. Please try again.",
    );
  }
  return response;
}
export async function apiData(...args) {
  return (await request(...args)).json();
}
export async function readEvents(response, handle) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const lines = (pending + value).split("\n");
    pending = lines.pop();
    for (const line of lines) {
      const data = line.replace(/^data: /, "").trim();
      if (data) handle(JSON.parse(data));
    }
  }
}
export function cartRows(result) {
  return result.items.map((item) => ({
    ...item,
    id: item.dish_id,
    restaurant: {
      id: result.restaurant_id,
      name: result.restaurant_name,
      is_open: true,
    },
  }));
}
