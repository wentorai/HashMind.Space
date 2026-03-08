import type { RequestConfig } from '@umijs/max';

export const request: RequestConfig = {
  errorConfig: {
    errorThrower: () => {},
    errorHandler: () => {},
  },
  requestInterceptors: [],
  responseInterceptors: [],
};
