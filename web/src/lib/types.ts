/** A laptop registered to the signed-in user. */
export type Device = {
  id: string;
  name: string;
  last_seen_at: string | null;
  online: boolean;
};

export type PairRequestResult = {
  code: string;
  poll_token: string;
  expires_in: number;
};

export type PairApproveResult = {
  device_id: string;
  name: string;
};

export type PairPollResult =
  | { status: "pending" }
  | { status: "approved"; device_id: string; secret: string };

/** Any message the backend sends over the phone socket. */
export type ServerMessage = {
  type: string;
  [key: string]: unknown;
};

export type DeviceStatusMessage = ServerMessage & {
  type: "device.status";
  device_id: string;
  online: boolean;
};

export type SocketErrorMessage = ServerMessage & {
  type: "error";
  message: string;
};
