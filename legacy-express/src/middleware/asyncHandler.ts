import type { Request, Response, NextFunction, RequestHandler } from 'express';

// Express 4 n'attrape pas les rejets de promesses : on les transmet à errorHandler.
export function asyncHandler(
  fn: (req: Request, res: Response, next: NextFunction) => Promise<unknown>,
): RequestHandler {
  return (req, res, next) => {
    fn(req, res, next).catch(next);
  };
}
