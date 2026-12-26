// 仅在服务端显式开启时使用。照片、缩略图和 Blob URL 都不写入浏览器存储。
class TripPortrait {
  constructor(config, api, onStage) {
    this.config = config;
    this.api = api;
    this.onStage = onStage;
    this.ticket = null;
    this.root = "/road/portraits";
    this.prints = new Map();
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && this.ticket) this.check(this.ticket);
    });
  }

  async lookup(requestId) {
    return this.api(this.root + "/" + requestId);
  }

  submit(image, requestId) {
    return this.api(this.root, {
      image,
      consent: this.config.consent,
      request_id: requestId,
    });
  }

  thumbnail(look) {
    return this.root + "/" + this.ticket.id + "/" + look + ".webp";
  }

  async remove(id = this.ticket?.id) {
    if (!id) return;
    const response = await fetch(this.root + "/" + id, {
      method: "DELETE",
      signal: AbortSignal.timeout?.(10000),
    });
    if (!response.ok && response.status !== 404)
      throw new Error("暂时未能清除人物");
    if (id === this.ticket?.id) this.reset();
  }

  release() {
    clearTimeout(this.timer);
    clearTimeout(this.expiry);
    for (const item of this.prints.values()) {
      item.controller.abort();
      if (item.url) URL.revokeObjectURL(item.url);
    }
    this.prints.clear();
  }

  reset() {
    this.release();
    this.ticket = null;
  }

  use(ticket) {
    this.reset();
    this.ticket = ticket;
    this.update(
      ticket,
      ticket.stage,
      ticket.seconds_left ?? this.config.minutes * 60,
      ticket.steps,
    );
    if (!ticket.stage) this.check(ticket);
  }

  update(current, stage, left, steps) {
    if (this.ticket !== current || current.stage === "expired") return;
    if (Number.isFinite(left)) {
      const ttl = Math.max(0, left * 1000);
      current.expires = Date.now() + ttl;
      clearTimeout(this.expiry);
      this.expiry = setTimeout(() => this.update(current, "expired"), ttl);
    }
    clearTimeout(this.timer);
    current.stage = stage;
    current.steps = steps;
    if (stage === "expired") this.release();
    this.onStage(stage);
    if (["queued", "painting", "finishing", "offline"].includes(stage))
      this.timer = setTimeout(
        () => this.check(current),
        stage === "offline" ? 3000 : 1000,
      );
  }

  async check(current) {
    if (this.ticket !== current || current.stage === "expired") return;
    if (Date.now() >= current.expires) return this.update(current, "expired");
    try {
      const reply = await this.lookup(current.id);
      this.update(current, reply.stage, reply.seconds_left, reply.steps);
    } catch (err) {
      this.update(current, err.status === 404 ? "expired" : "offline");
    }
  }

  // 按下最后一个答案即冲印。最近三张成片在内存中复用，连续试装时取消已过时的请求。
  print(key) {
    const current = this.ticket;
    if (current.stage === "expired" || Date.now() >= current.expires) {
      this.update(current, "expired");
      return Promise.reject(
        Object.assign(new Error("人物已过期，换张自拍就能继续。"), {
          status: 404,
        }),
      );
    }
    for (const [id, old] of this.prints) {
      if (id !== key && !old.url) {
        this.prints.delete(id);
        old.controller.abort();
      }
    }
    if (this.prints.has(key)) {
      const hit = this.prints.get(key);
      this.prints.delete(key);
      this.prints.set(key, hit);
      return hit.promise;
    }
    const item = { controller: new AbortController() };
    this.prints.set(key, item);
    item.promise = this.fetchCard(current, key, item.controller.signal)
      .then((blob) => {
        if (this.ticket !== current || this.prints.get(key) !== item)
          throw new Error("人物已经更换");
        this.update(current, "ready");
        item.url = URL.createObjectURL(blob);
        if (this.prints.size > 3) {
          const oldest = this.prints.keys().next().value;
          URL.revokeObjectURL(this.prints.get(oldest).url);
          this.prints.delete(oldest);
        }
        return item.url;
      })
      .catch((err) => {
        if (this.prints.get(key) === item) this.prints.delete(key);
        if (err.status === 404) this.update(current, "expired");
        if (err.status === 422) this.update(current, "failed");
        throw err;
      });
    return item.promise;
  }

  async fetchCard(current, key, cancel) {
    const endpoint = this.root + "/" + current.id + "/" + key + ".png";
    while (current === this.ticket && !cancel.aborted) {
      const signal =
        AbortSignal.any && AbortSignal.timeout
          ? AbortSignal.any([cancel, AbortSignal.timeout(15000)])
          : cancel;
      const response = await fetch(endpoint, { signal });
      if (response.status === 202) {
        const progress = await response.json();
        this.update(
          current,
          progress.stage,
          progress.seconds_left,
          progress.steps,
        );
        await new Promise((resolve) => setTimeout(resolve, 200));
        continue;
      }
      if (!response.ok) {
        const detail = await response.json();
        throw Object.assign(new Error(detail.error), {
          status: response.status,
        });
      }
      if (response.headers.get("Content-Type") !== "image/png")
        throw new Error("冲印未完成");
      return response.blob();
    }
    throw new Error("人物已经更换");
  }
}
