export interface ReservationState {
    reservationActive?: boolean;
    active?: boolean;
    writerCount?: number;
    writer_count?: number;
    ownPaths?: string[];
    own_paths?: string[];
    activePaths?: string[];
    active_paths?: string[];
}
export interface ToolLookups {
    roots?: Map<string, string>;
    primary?: Map<string, boolean>;
    reservation?: {
        path: string;
        state: ReservationState;
    };
}
export declare function readReservationState(directory: string, stateFile: string, lookups?: ToolLookups): ReservationState;
