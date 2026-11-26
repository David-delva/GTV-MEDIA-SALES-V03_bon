// =============================================================================
// Limiteur de tentatives en mémoire (protection force brute sur le login).
// Fenêtre fixe : après `max` échecs, la clé est bloquée jusqu'à la fin de la fenêtre.
// Limite : état propre à un processus (à remplacer par Redis si plusieurs instances).
// =============================================================================

export class AttemptLimiter {
  private entries = new Map<string, { count: number; resetAt: number }>();

  constructor(
    private readonly max: number,
    private readonly windowMs: number,
    private readonly now: () => number = Date.now,
  ) {
    const timer = setInterval(() => this.sweep(), windowMs);
    timer.unref(); // ne retient pas le process
  }

  /** Secondes restantes avant déblocage, 0 si la clé n'est pas bloquée. */
  retryAfterSeconds(key: string): number {
    const e = this.entries.get(key);
    if (!e) return 0;
    if (e.resetAt <= this.now()) {
      this.entries.delete(key);
      return 0;
    }
    return e.count >= this.max ? Math.ceil((e.resetAt - this.now()) / 1000) : 0;
  }

  recordFailure(key: string): void {
    const t = this.now();
    const e = this.entries.get(key);
    if (!e || e.resetAt <= t) {
      this.entries.set(key, { count: 1, resetAt: t + this.windowMs });
    } else {
      e.count += 1;
    }
  }

  reset(key: string): void {
    this.entries.delete(key);
  }

  private sweep(): void {
    const t = this.now();
    for (const [k, e] of this.entries) if (e.resetAt <= t) this.entries.delete(k);
  }
}
