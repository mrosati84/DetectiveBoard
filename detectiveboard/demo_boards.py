"""Static read-only demo boards linked from ``/detective-board-template``.

Payloads match the exact JSON shape returned by ``get_shared_board_payload``
so ``templates/shared.html`` and ``static/js/shared.js`` can render them
directly with zero database dependencies.
"""

from __future__ import annotations

import copy

DEMO_BOARDS: dict[str, dict[str, object]] = {
    "murder-mystery": {
        "board": {
            "id": 1,
            "name": "Blackwood Manor Murder Mystery",
        },
        "cards": [
            {
                "id": 101,
                "title": "Lord Alistair Blackwood",
                "description": (
                    "Victim. Found in the conservatory at 11:15 PM. "
                    "Had threatened to disinherit his family earlier that evening."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 110,
                "pin_position": "center",
                "inactive": False,
                "color": "#2a1e14",
                "z_index": 1,
                "width": 230,
                "height": None,
            },
            {
                "id": 102,
                "title": "Lady Clara Hartwell",
                "description": (
                    "Niece and sole heir under the old will. Claims she was "
                    "in the drawing room, but no one saw her after 10:40 PM."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 120,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 2,
                "width": 230,
                "height": None,
            },
            {
                "id": 103,
                "title": "Dr. Edmund Vance",
                "description": (
                    "Family physician for 12 years. Keeps foxglove tincture "
                    "in his locked dispensary bag. Deeply in debt."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 120,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 3,
                "width": 230,
                "height": None,
            },
            {
                "id": 104,
                "title": "Empty Digitalis Vial",
                "description": (
                    "Recovered behind the potted ferns in the greenhouse. "
                    "Label peeled off, stopper missing."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 380,
                "pin_position": "left",
                "inactive": False,
                "color": "#d5e8d0",
                "z_index": 4,
                "width": 230,
                "height": None,
            },
            {
                "id": 105,
                "title": "Conservatory — 11:00 PM",
                "description": (
                    "French doors bolted from the inside. Single muddy boot "
                    "print by the side latch and a cold teacup on the table."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 380,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 5,
                "width": 230,
                "height": None,
            },
            {
                "id": 106,
                "title": "Revised Will (Oct 12)",
                "description": (
                    "Unsigned draft found in the study desk leaving the "
                    "estate to the local hospital instead of Lady Clara."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 380,
                "pin_position": "right",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 6,
                "width": 230,
                "height": None,
            },
        ],
        "notes": [
            {
                "id": 201,
                "content": "Did the gardener lie about locking the side gate at 10:30?",
                "pos_x": 130,
                "pos_y": 620,
                "z_index": 7,
                "width": 195,
                "height": 135,
            },
            {
                "id": 202,
                "content": "Clara & Dr. Vance argued in the study right after dinner.",
                "pos_x": 475,
                "pos_y": 620,
                "z_index": 8,
                "width": 195,
                "height": 135,
            },
            {
                "id": 203,
                "content": "Check whose monogram is on the missing vial stopper.",
                "pos_x": 825,
                "pos_y": 620,
                "z_index": 9,
                "width": 195,
                "height": 135,
            },
        ],
        "symbols": [
            {
                "id": 301,
                "symbol_type": "skull",
                "color": "#d9412e",
                "pos_x": 380,
                "pos_y": 130,
                "width": 54,
                "height": 54,
                "rotation": -8,
                "z_index": 10,
            },
            {
                "id": 302,
                "symbol_type": "magnifier",
                "color": "#2a1e14",
                "pos_x": 725,
                "pos_y": 405,
                "width": 56,
                "height": 56,
                "rotation": 12,
                "z_index": 11,
            },
            {
                "id": 303,
                "symbol_type": "key",
                "color": "#e8b931",
                "pos_x": 375,
                "pos_y": 410,
                "width": 54,
                "height": 54,
                "rotation": -15,
                "z_index": 12,
            },
        ],
        "connections": [
            {"id": 401, "card_id_1": 101, "card_id_2": 105},
            {"id": 402, "card_id_1": 102, "card_id_2": 106},
            {"id": 403, "card_id_1": 102, "card_id_2": 105},
            {"id": 404, "card_id_1": 103, "card_id_2": 104},
            {"id": 405, "card_id_1": 104, "card_id_2": 105},
            {"id": 406, "card_id_1": 101, "card_id_2": 106},
            {"id": 407, "card_id_1": 103, "card_id_2": 101},
        ],
    },
    "true-crime": {
        "board": {
            "id": 2,
            "name": "Route 9 Disappearance — Case File",
        },
        "cards": [
            {
                "id": 101,
                "title": "Last Sighting — Pinecrest Gas",
                "description": (
                    "CCTV confirms Hannah paid in cash at 8:15 PM on Oct 4. "
                    "Attendant recalls a dark pickup idling by the air pump."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 1,
                "width": 230,
                "height": None,
            },
            {
                "id": 102,
                "title": "Abandoned Sedan — Mile 42",
                "description": (
                    "Found unlocked on the shoulder at 8:40 PM with hazards "
                    "flashing. Purse on passenger seat; keys and phone gone."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 380,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 2,
                "width": 230,
                "height": None,
            },
            {
                "id": 103,
                "title": "Marcus Bell (Ex-Partner)",
                "description": (
                    "Phone powered off from 7:50 PM to 11:20 PM. Claims he "
                    "was home alone; neighbor did not see his truck in drive."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 3,
                "width": 230,
                "height": None,
            },
            {
                "id": 104,
                "title": "Critical Timeline (Oct 4)",
                "description": (
                    "8:15 PM Pinecrest Gas · 8:32 PM Tower B ping · "
                    "8:40 PM car spotted at Mile 42 · 9:05 PM trooper arrives."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#2a1e14",
                "z_index": 4,
                "width": 230,
                "height": None,
            },
            {
                "id": 105,
                "title": "Tollbooth Camera Gap",
                "description": (
                    "Northbound Exit 11 camera was offline for maintenance "
                    "between 8:00 and 8:45 PM. Southbound logs intact."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 380,
                "pin_position": "left",
                "inactive": False,
                "color": "#d5e8d0",
                "z_index": 5,
                "width": 230,
                "height": None,
            },
            {
                "id": 106,
                "title": "Diner Waitress Tip (Source: Ep. 4)",
                "description": (
                    "Reported seeing someone matching Hannah's jacket arguing "
                    "near the payphone at 7:45 PM — 20 minutes before gas stop."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 380,
                "pin_position": "right",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 6,
                "width": 230,
                "height": None,
            },
        ],
        "notes": [
            {
                "id": 201,
                "content": "Check highway patrol dashcam logs between 8:15 and 9:00 PM.",
                "pos_x": 130,
                "pos_y": 620,
                "z_index": 7,
                "width": 195,
                "height": 135,
            },
            {
                "id": 202,
                "content": "Tower B ping is 4 miles south of Mile 42 — wrong direction?",
                "pos_x": 475,
                "pos_y": 620,
                "z_index": 8,
                "width": 195,
                "height": 135,
            },
            {
                "id": 203,
                "content": "Verify whether the diner payphone records were ever pulled.",
                "pos_x": 825,
                "pos_y": 620,
                "z_index": 9,
                "width": 195,
                "height": 135,
            },
        ],
        "symbols": [
            {
                "id": 301,
                "symbol_type": "pin",
                "color": "#d9412e",
                "pos_x": 380,
                "pos_y": 140,
                "width": 52,
                "height": 52,
                "rotation": 10,
                "z_index": 10,
            },
            {
                "id": 302,
                "symbol_type": "question",
                "color": "#e8b931",
                "pos_x": 725,
                "pos_y": 140,
                "width": 54,
                "height": 54,
                "rotation": -6,
                "z_index": 11,
            },
            {
                "id": 303,
                "symbol_type": "eye",
                "color": "#2e8b57",
                "pos_x": 375,
                "pos_y": 405,
                "width": 56,
                "height": 56,
                "rotation": 0,
                "z_index": 12,
            },
        ],
        "connections": [
            {"id": 401, "card_id_1": 101, "card_id_2": 104},
            {"id": 402, "card_id_1": 104, "card_id_2": 102},
            {"id": 403, "card_id_1": 103, "card_id_2": 101},
            {"id": 404, "card_id_1": 103, "card_id_2": 105},
            {"id": 405, "card_id_1": 105, "card_id_2": 102},
            {"id": 406, "card_id_1": 106, "card_id_2": 104},
        ],
    },
    "novel-plot": {
        "board": {
            "id": 3,
            "name": "The Glass Alibi — Novel Plot Board",
        },
        "cards": [
            {
                "id": 101,
                "title": "Mara Chen (Protagonist)",
                "description": (
                    "Wants to clear her father's name before the estate auction. "
                    "Hiding a gambling debt that makes her look guilty in Act I."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 1,
                "width": 230,
                "height": None,
            },
            {
                "id": 102,
                "title": "The Forged Letter (Ch. 14 Twist)",
                "description": (
                    "Appears to be her father's confession, but the watermark "
                    "was only printed after his death. Exposes the real culprit."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 2,
                "width": 230,
                "height": None,
            },
            {
                "id": 103,
                "title": "Julian's Sudden Trip (Red Herring)",
                "description": (
                    "Mara's brother vanishes to Lisbon right after the theft. "
                    "Resolved in Ch. 11: he was tracking the real buyer."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 380,
                "pin_position": "center",
                "inactive": True,
                "color": "#d5e8d0",
                "z_index": 3,
                "width": 230,
                "height": None,
            },
            {
                "id": 104,
                "title": "Inspector Reyes (Antagonist)",
                "description": (
                    "Leads the official inquiry while quietly burying witness "
                    "statements that point to the harbor syndicate."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#2a1e14",
                "z_index": 4,
                "width": 230,
                "height": None,
            },
            {
                "id": 105,
                "title": "Harbor Warehouse Fire (Act II)",
                "description": (
                    "Midpoint set piece. Destroys the shipping manifests, "
                    "forcing Mara to rely on a single rescued ledger page."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 380,
                "pin_position": "left",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 5,
                "width": 230,
                "height": None,
            },
            {
                "id": 106,
                "title": "Missing Ledger Page (Ch. 3 Clue)",
                "description": (
                    "Foreshadowing planted early in the study scene. Lists "
                    "the paper mill that supplies the forged watermark."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 380,
                "pin_position": "center",
                "inactive": False,
                "color": "#d5e8d0",
                "z_index": 6,
                "width": 230,
                "height": None,
            },
        ],
        "notes": [
            {
                "id": 201,
                "content": "Plant the paper-mill watermark in Ch. 2 so the Ch. 14 twist feels earned!",
                "pos_x": 280,
                "pos_y": 620,
                "z_index": 7,
                "width": 210,
                "height": 135,
            },
            {
                "id": 202,
                "content": "Resolve Julian's alibi before midpoint so reader suspicion pivots to Reyes.",
                "pos_x": 650,
                "pos_y": 620,
                "z_index": 8,
                "width": 210,
                "height": 135,
            },
        ],
        "symbols": [
            {
                "id": 301,
                "symbol_type": "star",
                "color": "#e8b931",
                "pos_x": 380,
                "pos_y": 140,
                "width": 52,
                "height": 52,
                "rotation": -10,
                "z_index": 9,
            },
            {
                "id": 302,
                "symbol_type": "exclamation",
                "color": "#d9412e",
                "pos_x": 725,
                "pos_y": 140,
                "width": 52,
                "height": 52,
                "rotation": 8,
                "z_index": 10,
            },
            {
                "id": 303,
                "symbol_type": "arrow",
                "color": "#2a1e14",
                "pos_x": 725,
                "pos_y": 405,
                "width": 56,
                "height": 56,
                "rotation": 180,
                "z_index": 11,
            },
        ],
        "connections": [
            {"id": 401, "card_id_1": 101, "card_id_2": 102},
            {"id": 402, "card_id_1": 101, "card_id_2": 103},
            {"id": 403, "card_id_1": 106, "card_id_2": 102},
            {"id": 404, "card_id_1": 104, "card_id_2": 105},
            {"id": 405, "card_id_1": 105, "card_id_2": 102},
            {"id": 406, "card_id_1": 101, "card_id_2": 104},
        ],
    },
    "rpg-campaign": {
        "board": {
            "id": 4,
            "name": "Shadows of Dunhaven — RPG Campaign",
        },
        "cards": [
            {
                "id": 101,
                "title": "Duke Malrik Varn",
                "description": (
                    "Publicly funds city reconstruction while secretly "
                    "financing the Order of the Ash Lantern from mint skims."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#2a1e14",
                "z_index": 1,
                "width": 230,
                "height": None,
            },
            {
                "id": 102,
                "title": "Order of the Ash Lantern",
                "description": (
                    "Cult operating out of flooded cisterns beneath the High "
                    "Quarter. Collecting sunstones for the Solstice ritual."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5d0c8",
                "z_index": 2,
                "width": 230,
                "height": None,
            },
            {
                "id": 103,
                "title": "Old Dunhaven Sewer Map",
                "description": (
                    "Stolen from the Guild of Masons. Red ink marks three "
                    "sealed sluice gates leading under the Royal Mint."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 380,
                "pin_position": "left",
                "inactive": False,
                "color": "#d5e8d0",
                "z_index": 3,
                "width": 230,
                "height": None,
            },
            {
                "id": 104,
                "title": "Session 7: The Mint Heist",
                "description": (
                    "Party escaped with the ledger but tripped an arcane alarm. "
                    "They now owe the Thieves' Guild a favor before new moon."
                ),
                "image_path": None,
                "pos_x": 460,
                "pos_y": 380,
                "pin_position": "center",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 4,
                "width": 230,
                "height": None,
            },
            {
                "id": 105,
                "title": "Captain Brella (Harbor Watch)",
                "description": (
                    "Suspiciously pulled patrols off Pier 4 the night the "
                    "sunstone shipment arrived. Potential ally if blackmail breaks."
                ),
                "image_path": None,
                "pos_x": 110,
                "pos_y": 380,
                "pin_position": "right",
                "inactive": False,
                "color": "#f5e6c8",
                "z_index": 5,
                "width": 230,
                "height": None,
            },
            {
                "id": 106,
                "title": "Smuggled Sunstone Crate",
                "description": (
                    "Manifest lists 'lamp oil' from Oakhaven. Two crates still "
                    "unaccounted for after the Pier 4 ambush."
                ),
                "image_path": None,
                "pos_x": 810,
                "pos_y": 115,
                "pin_position": "center",
                "inactive": False,
                "color": "#d5e8d0",
                "z_index": 6,
                "width": 230,
                "height": None,
            },
        ],
        "notes": [
            {
                "id": 201,
                "content": "Who sold the party out in Session 7? They suspect Vex the fence.",
                "pos_x": 130,
                "pos_y": 620,
                "z_index": 7,
                "width": 195,
                "height": 135,
            },
            {
                "id": 202,
                "content": "GM note: Brella's brother is held at the Old Mill warehouse.",
                "pos_x": 475,
                "pos_y": 620,
                "z_index": 8,
                "width": 195,
                "height": 135,
            },
            {
                "id": 203,
                "content": "Session 8 hook: sluice gate key is in Varn's townhouse safe.",
                "pos_x": 825,
                "pos_y": 620,
                "z_index": 9,
                "width": 195,
                "height": 135,
            },
        ],
        "symbols": [
            {
                "id": 301,
                "symbol_type": "house",
                "color": "#2a1e14",
                "pos_x": 380,
                "pos_y": 140,
                "width": 54,
                "height": 54,
                "rotation": -5,
                "z_index": 10,
            },
            {
                "id": 302,
                "symbol_type": "skull",
                "color": "#d9412e",
                "pos_x": 725,
                "pos_y": 140,
                "width": 54,
                "height": 54,
                "rotation": 10,
                "z_index": 11,
            },
            {
                "id": 303,
                "symbol_type": "key",
                "color": "#e8b931",
                "pos_x": 725,
                "pos_y": 405,
                "width": 54,
                "height": 54,
                "rotation": -12,
                "z_index": 12,
            },
        ],
        "connections": [
            {"id": 401, "card_id_1": 101, "card_id_2": 102},
            {"id": 402, "card_id_1": 102, "card_id_2": 106},
            {"id": 403, "card_id_1": 106, "card_id_2": 103},
            {"id": 404, "card_id_1": 103, "card_id_2": 104},
            {"id": 405, "card_id_1": 104, "card_id_2": 105},
            {"id": 406, "card_id_1": 105, "card_id_2": 102},
            {"id": 407, "card_id_1": 101, "card_id_2": 104},
        ],
    },
}


def get_demo_board_payload(slug: str) -> dict[str, object] | None:
    """Return a deep copy of the demo board payload for ``slug``, or ``None``."""
    board = DEMO_BOARDS.get(slug)
    if board is None:
        return None
    return copy.deepcopy(board)
