import { AttemptLimiter } from './attemptLimiter';

describe('AttemptLimiter', () => {
  it('bloque après le maximum d’échecs puis débloque à la fin de la fenêtre', () => {
    let now = 1_000_000;
    const limiter = new AttemptLimiter(3, 60_000, () => now);

    for (let i = 0; i < 2; i++) limiter.recordFailure('k');
    expect(limiter.retryAfterSeconds('k')).toBe(0);

    limiter.recordFailure('k');
    expect(limiter.retryAfterSeconds('k')).toBe(60);

    now += 30_000;
    expect(limiter.retryAfterSeconds('k')).toBe(30);

    now += 30_000;
    expect(limiter.retryAfterSeconds('k')).toBe(0);
  });

  it('reset() lève le blocage et les clés sont indépendantes', () => {
    const limiter = new AttemptLimiter(1, 60_000, () => 0);
    limiter.recordFailure('a');
    expect(limiter.retryAfterSeconds('a')).toBeGreaterThan(0);
    expect(limiter.retryAfterSeconds('b')).toBe(0);
    limiter.reset('a');
    expect(limiter.retryAfterSeconds('a')).toBe(0);
  });
});
