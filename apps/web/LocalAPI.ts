/** Keep credentials out of query keys, persisted drafts and diagnostics. */
export async function accountRequest<T>(
  path: string,
  options: {
    body?: Record<string, string>;
    csrf?: string;
    update?: boolean;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const { body, csrf, update, signal } = options;
  let response: Response;
  try {
    response = await fetch("/auth/local/" + path, {
      method: body ? (update ? "PUT" : "POST") : "GET",
      cache: "no-store",
      credentials: "same-origin",
      redirect: "error",
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(csrf ? { "X-CSRF": csrf } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: signal || AbortSignal.timeout(20000),
    });
  } catch {
    throw Error(
      "Нет ответа от EzArch. Проверьте подключение и повторите попытку.",
    );
  }
  if (response.status === 401 && csrf) {
    document.body.inert = true;
    location.replace("/login?error=expired");
    throw Error("Сеанс завершён.");
  }
  if (response.status === 429)
    throw Error("Слишком много попыток. Попробуйте через 15 минут.");
  if (response.status >= 500)
    throw Error("Сервис временно недоступен. Повторите попытку позже.");
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path === "login")
      throw Error("Проверьте логин и пароль.");
    if (response.status === 412)
      throw Error(
        "Другой администратор уже изменил эту запись. Закройте форму и обновите список.",
      );
    if (typeof data?.detail === "string") throw Error(data.detail);
    throw Error("Не удалось сохранить изменения. Проверьте заполненные поля.");
  }
  if (!data) throw Error("Не удалось получить ответ от EzArch.");
  return data as T;
}
