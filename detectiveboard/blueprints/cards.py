"""Card API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import (
    CARD_DESCRIPTION_MAX_LEN,
    CARD_MAX_HEIGHT,
    CARD_MAX_WIDTH,
    CARD_MIN_HEIGHT,
    CARD_MIN_WIDTH,
    CARD_TITLE_MAX_LEN,
)
from detectiveboard.database import db_session
from detectiveboard.realtime import emit_board_event
from detectiveboard.services import boards as boards_service
from detectiveboard.services import cards as cards_service
from detectiveboard.services.uploads import (
    delete_upload_file,
    save_uploaded_card_image,
)
from detectiveboard.validation import (
    InvalidRequestError,
    optional_finite_float,
    optional_str,
    parse_bool,
    parse_finite_float,
    parse_int,
    require_str,
    validate_card_color,
    validate_dimension,
    validate_pin_position,
)

bp = Blueprint("cards", __name__)


@bp.route("/api/boards/<int:board_id>/cards", methods=["POST"])
@require_auth
def create_card(board_id: int) -> Response | tuple[Response, int]:
    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    max_cards = cast("int", current_app.config["MAX_CARDS_PER_BOARD"])
    new_image_path: str | None = None
    try:
        with db_session() as session:
            if not boards_service.board_is_accessible(
                session, board_id, current_user_id()
            ):
                return jsonify({"error": "Board not found"}), 404

            if request.is_json:
                data = json_body()
                title = require_str(
                    data,
                    "title",
                    strip=True,
                    missing_message="Title is required",
                    max_length=CARD_TITLE_MAX_LEN,
                    too_long_message=(
                        f"Title must be at most {CARD_TITLE_MAX_LEN} characters"
                    ),
                )
                description = optional_str(
                    data,
                    "description",
                    strip=True,
                    empty_to_none=True,
                    max_length=CARD_DESCRIPTION_MAX_LEN,
                    too_long_message=(
                        f"Description must be at most "
                        f"{CARD_DESCRIPTION_MAX_LEN} characters"
                    ),
                )
                pos_x = optional_finite_float(data, "pos_x", default=200.0)
                pos_y = optional_finite_float(data, "pos_y", default=150.0)
                pin_position = (
                    validate_pin_position(data["pin_position"])
                    if "pin_position" in data and data["pin_position"] is not None
                    else "center"
                )
                inactive = (
                    parse_bool(data["inactive"], "inactive")
                    if "inactive" in data and data["inactive"] is not None
                    else False
                )
                color = validate_card_color(data.get("color"))
                width = (
                    validate_dimension(
                        data["width"],
                        "width",
                        min_value=CARD_MIN_WIDTH,
                        max_value=CARD_MAX_WIDTH,
                    )
                    if "width" in data
                    else None
                )
                height = (
                    validate_dimension(
                        data["height"],
                        "height",
                        min_value=CARD_MIN_HEIGHT,
                        max_value=CARD_MAX_HEIGHT,
                    )
                    if "height" in data
                    else None
                )
                image_path: str | None = None
            else:
                form = request.form
                title: str | None = (
                    optional_str(
                        form,
                        "title",
                        strip=True,
                        empty_to_none=True,
                        max_length=CARD_TITLE_MAX_LEN,
                        too_long_message=(
                            f"Title must be at most {CARD_TITLE_MAX_LEN} characters"
                        ),
                    )
                    if "title" in form
                    else None
                )
                description = optional_str(
                    form,
                    "description",
                    strip=True,
                    empty_to_none=True,
                    max_length=CARD_DESCRIPTION_MAX_LEN,
                    too_long_message=(
                        f"Description must be at most "
                        f"{CARD_DESCRIPTION_MAX_LEN} characters"
                    ),
                )
                pos_x = optional_finite_float(
                    form, "pos_x", default=200.0, allow_str=True, empty_as_default=True
                )
                pos_y = optional_finite_float(
                    form, "pos_y", default=150.0, allow_str=True, empty_as_default=True
                )
                raw_pin = form.get("pin_position")
                pin_position = (
                    validate_pin_position(raw_pin)
                    if raw_pin not in (None, "")
                    else "center"
                )
                raw_inactive = form.get("inactive")
                inactive = (
                    parse_bool(raw_inactive, "inactive", allow_str=True)
                    if raw_inactive not in (None, "")
                    else False
                )
                color = validate_card_color(form.get("color"))
                raw_width = form.get("width")
                width = (
                    validate_dimension(
                        raw_width,
                        "width",
                        min_value=CARD_MIN_WIDTH,
                        max_value=CARD_MAX_WIDTH,
                        allow_str=True,
                    )
                    if raw_width not in (None, "")
                    else None
                )
                raw_height = form.get("height")
                height = (
                    validate_dimension(
                        raw_height,
                        "height",
                        min_value=CARD_MIN_HEIGHT,
                        max_value=CARD_MAX_HEIGHT,
                        allow_str=True,
                    )
                    if raw_height not in (None, "")
                    else None
                )

                try:
                    new_image_path = save_uploaded_card_image(
                        request.files.get("image")
                    )
                except ValueError as exc:
                    return jsonify({"error": str(exc)}), 400
                image_path = new_image_path
                if title is None and image_path is None:
                    raise InvalidRequestError("Title is required")

            card = cards_service.create_card(
                session,
                board_id,
                title,
                description,
                pos_x,
                pos_y,
                pin_position,
                inactive,
                color,
                image_path,
                width=width,
                height=height,
                max_cards=max_cards,
            )
            session.commit()
    except Exception:
        if new_image_path:
            _ = delete_upload_file(new_image_path, upload_folder)
        raise
    emit_board_event(board_id, "card:created", {"board_id": board_id, "card": card})
    return jsonify(card), 201


@bp.route("/api/cards/<int:card_id>", methods=["PUT"])
@require_auth
def update_card(card_id: int) -> Response | tuple[Response, int]:
    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    new_image_path: str | None = None
    old_image_path: str | None = None
    updates: dict[str, object] = {}
    try:
        with db_session() as session:
            if not cards_service.card_is_accessible(
                session, card_id, current_user_id()
            ):
                return jsonify({"error": "Card not found"}), 404

            existing = cards_service.get_card_title_and_image(session, card_id)
            if existing is None:
                return jsonify({"error": "Card not found"}), 404
            existing_title, existing_image_path = existing

            content_type = request.content_type or ""
            if "multipart/form-data" in content_type:
                form = request.form
                raw_remove_image = form.get("remove_image")
                remove_image = (
                    parse_bool(raw_remove_image, "remove_image", allow_str=True)
                    if raw_remove_image not in (None, "")
                    else False
                )
                try:
                    new_image_path = save_uploaded_card_image(
                        request.files.get("image")
                    )
                except ValueError as exc:
                    return jsonify({"error": str(exc)}), 400

                is_partial_image_update = (
                    new_image_path is not None
                    and "title" not in form
                    and "description" not in form
                    and "pin_position" not in form
                    and "inactive" not in form
                    and "color" not in form
                    and not remove_image
                )
                if is_partial_image_update:
                    updates["image_path"] = new_image_path
                    raw_width = form.get("width")
                    if raw_width not in (None, ""):
                        updates["width"] = validate_dimension(
                            raw_width,
                            "width",
                            min_value=CARD_MIN_WIDTH,
                            max_value=CARD_MAX_WIDTH,
                            allow_str=True,
                        )
                    raw_height = form.get("height")
                    if raw_height not in (None, ""):
                        updates["height"] = validate_dimension(
                            raw_height,
                            "height",
                            min_value=CARD_MIN_HEIGHT,
                            max_value=CARD_MAX_HEIGHT,
                            allow_str=True,
                        )
                else:
                    if "title" not in form:
                        raise InvalidRequestError("Title is required")
                    updates["title"] = optional_str(
                        form,
                        "title",
                        strip=True,
                        empty_to_none=True,
                        max_length=CARD_TITLE_MAX_LEN,
                        too_long_message=(
                            f"Title must be at most {CARD_TITLE_MAX_LEN} characters"
                        ),
                    )
                    updates["description"] = optional_str(
                        form,
                        "description",
                        strip=True,
                        empty_to_none=True,
                        max_length=CARD_DESCRIPTION_MAX_LEN,
                        too_long_message=(
                            f"Description must be at most "
                            f"{CARD_DESCRIPTION_MAX_LEN} characters"
                        ),
                    )
                    raw_pos_x = form.get("pos_x")
                    if raw_pos_x not in (None, ""):
                        updates["pos_x"] = parse_finite_float(
                            raw_pos_x, "pos_x", allow_str=True
                        )
                    raw_pos_y = form.get("pos_y")
                    if raw_pos_y not in (None, ""):
                        updates["pos_y"] = parse_finite_float(
                            raw_pos_y, "pos_y", allow_str=True
                        )
                    raw_pin = form.get("pin_position")
                    if raw_pin not in (None, ""):
                        updates["pin_position"] = validate_pin_position(raw_pin)
                    raw_inactive = form.get("inactive")
                    updates["inactive"] = (
                        parse_bool(raw_inactive, "inactive", allow_str=True)
                        if raw_inactive not in (None, "")
                        else False
                    )
                    updates["color"] = validate_card_color(form.get("color"))
                    raw_width = form.get("width")
                    if raw_width not in (None, ""):
                        updates["width"] = validate_dimension(
                            raw_width,
                            "width",
                            min_value=CARD_MIN_WIDTH,
                            max_value=CARD_MAX_WIDTH,
                            allow_str=True,
                        )
                    raw_height = form.get("height")
                    if raw_height not in (None, ""):
                        updates["height"] = validate_dimension(
                            raw_height,
                            "height",
                            min_value=CARD_MIN_HEIGHT,
                            max_value=CARD_MAX_HEIGHT,
                            allow_str=True,
                        )
                    if new_image_path:
                        updates["image_path"] = new_image_path
                    elif remove_image:
                        updates["image_path"] = None
            else:
                data = json_body()
                if "title" in data:
                    updates["title"] = optional_str(
                        data,
                        "title",
                        strip=True,
                        allow_none=True,
                        empty_to_none=True,
                        max_length=CARD_TITLE_MAX_LEN,
                        too_long_message=(
                            f"Title must be at most {CARD_TITLE_MAX_LEN} characters"
                        ),
                    )
                if "description" in data:
                    updates["description"] = optional_str(
                        data,
                        "description",
                        strip=True,
                        empty_to_none=True,
                        max_length=CARD_DESCRIPTION_MAX_LEN,
                        too_long_message=(
                            f"Description must be at most "
                            f"{CARD_DESCRIPTION_MAX_LEN} characters"
                        ),
                    )
                if "pos_x" in data:
                    updates["pos_x"] = parse_finite_float(data["pos_x"], "pos_x")
                if "pos_y" in data:
                    updates["pos_y"] = parse_finite_float(data["pos_y"], "pos_y")
                if "color" in data:
                    updates["color"] = validate_card_color(data["color"])
                if "pin_position" in data:
                    updates["pin_position"] = validate_pin_position(
                        data["pin_position"]
                    )
                if "inactive" in data:
                    updates["inactive"] = parse_bool(data["inactive"], "inactive")
                if "remove_image" in data and parse_bool(
                    data["remove_image"], "remove_image"
                ):
                    updates["image_path"] = None
                if "z_index" in data:
                    updates["z_index"] = parse_int(data["z_index"], "z_index")
                if "width" in data:
                    updates["width"] = validate_dimension(
                        data["width"],
                        "width",
                        min_value=CARD_MIN_WIDTH,
                        max_value=CARD_MAX_WIDTH,
                    )
                if "height" in data:
                    updates["height"] = validate_dimension(
                        data["height"],
                        "height",
                        min_value=CARD_MIN_HEIGHT,
                        max_value=CARD_MAX_HEIGHT,
                    )
                if not updates:
                    return jsonify({"error": "Nothing to update"}), 400

            final_title = (
                cast("str | None", updates["title"])
                if "title" in updates
                else existing_title
            )
            final_image_path = (
                cast("str | None", updates["image_path"])
                if "image_path" in updates
                else existing_image_path
            )
            if final_title is None and final_image_path is None:
                raise InvalidRequestError("Title is required")

            if "image_path" in updates:
                old_image_path = existing_image_path
            board_id = cards_service.get_card_board_id(session, card_id)
            card = cards_service.update_card(session, card_id, updates)
            session.commit()
    except Exception:
        if new_image_path:
            _ = delete_upload_file(new_image_path, upload_folder)
        raise

    if (
        "image_path" in updates
        and old_image_path
        and old_image_path != updates["image_path"]
    ):
        _ = delete_upload_file(old_image_path, upload_folder)
    if board_id is not None:
        emit_board_event(board_id, "card:updated", {"board_id": board_id, "card": card})
    return jsonify(card)


@bp.route("/api/cards/<int:card_id>", methods=["DELETE"])
@require_auth
def delete_card(card_id: int) -> Response | tuple[Response, int]:
    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    with db_session() as session:
        if not cards_service.card_is_accessible(session, card_id, current_user_id()):
            return jsonify({"error": "Card not found"}), 404
        board_id = cards_service.get_card_board_id(session, card_id)
        old_image_path = cards_service.get_card_image_path(session, card_id)
        cards_service.delete_card(session, card_id)
        session.commit()
    if old_image_path:
        _ = delete_upload_file(old_image_path, upload_folder)
    if board_id is not None:
        emit_board_event(
            board_id, "card:deleted", {"board_id": board_id, "card_id": card_id}
        )
    return jsonify({"success": True})
