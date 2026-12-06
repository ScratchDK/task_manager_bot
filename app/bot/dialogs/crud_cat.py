from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from app.bot.dialogs.keyboards import get_return_keyboard
from app.bot.dialogs.states import CategoryStates
from app.bot.utils.message_manager import MessageManager
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.category_service import *
from app.services.user_service import get_user_by_chat_id_or_username

router = Router()


# --- Просмотр категорий /categories ---
@router.message(Command("categories"))
async def list_categories(message: types.Message, state: FSMContext, db: AsyncSession, t):
    await MessageManager.delete_before_new_dialog(message, state)

    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await MessageManager.add_and_send(state, message, t("errors.user_not_found_start"))
        return

    categories = await get_user_cats(db, user.id)

    if not categories:
        await MessageManager.add_and_send(state, message,
            t("categories.list_empty"),
            reply_markup=get_return_keyboard(t)
        )
        return

    response = t("categories.list_header") + "\n\n"
    for cat in categories:
        response += f"📁 {cat.name} (ID: {cat.id})\n"
    response += "\n\n" + t("categories.list_commands") + "\n"
    response += t("categories.cmd_new") + "\n"
    response += t("categories.cmd_edit") + "\n"
    response += t("categories.cmd_delete")

    await MessageManager.add_and_send(state, message, response, reply_markup=get_return_keyboard(t))


# --- Создание категории ---
@router.message(Command("new_category"))
async def start_create_category(message: types.Message, state: FSMContext, t):
    await MessageManager.delete_before_new_dialog(message, state)
    await state.set_state(CategoryStates.waiting_for_name)
    await MessageManager.add_and_send(state, message, t("categories.name_prompt"))


@router.message(CategoryStates.waiting_for_name)
async def process_category_name(message: types.Message, state: FSMContext, db: AsyncSession, t):
    await MessageManager.add_message(state, message)

    name = message.text.strip()
    if not name:
        await MessageManager.add_and_send(state, message, t("categories.name_empty"))
        return

    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await MessageManager.add_and_send(state, message, t("errors.use_start"))
        return

    category = await create_cat(db, user, name)

    await MessageManager.add_and_send(
        state, message,
        t("categories.created", name=category.name, id=category.id),
        reply_markup=get_return_keyboard(t)
    )


# --- Редактирование категории (диалог) ---
@router.message(Command("edit_category"))
async def start_edit_category(message: types.Message, state: FSMContext, t):
    await message.delete()
    await state.set_state(CategoryStates.waiting_for_edit_id)
    await MessageManager.add_and_send(state, message,
        t("categories.edit_id_prompt"),
        reply_markup=get_return_keyboard(t)
    )


@router.message(CategoryStates.waiting_for_edit_id)
async def process_edit_id(message: types.Message, state: FSMContext, db: AsyncSession, t):
    await MessageManager.add_message(state, message)
    try:
        category_id = int(message.text.strip())
    except ValueError:
        await MessageManager.add_and_send(state, message, t("categories.id_not_number"))
        return

    # Проверяем, существует ли категория
    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await message.answer(t("errors.use_start"))
        await state.clear()
        return

    category = await get_cat_by_id(db, category_id, user.id)
    if not category:
        await MessageManager.add_and_send(state, message,
            t("categories.not_found_retry", id=category_id)
        )
        return

    # Сохраняем ID в состояние
    await state.update_data(edit_category_id=category_id)

    await state.set_state(CategoryStates.waiting_for_edit_name)
    await MessageManager.add_and_send(state, message,
        t("categories.edit_name_prompt", name=category.name)
    )


@router.message(CategoryStates.waiting_for_edit_name)
async def process_edit_name(message: types.Message, state: FSMContext, db: AsyncSession, t):
    await MessageManager.add_message(state, message)

    new_name = message.text.strip()
    if not new_name:
        await MessageManager.add_and_send(state, message, t("categories.name_empty"))
        return

    data = await state.get_data()
    category_id = data.get("edit_category_id")

    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await MessageManager.add_and_send(state, message, t("errors.use_start"))
        return

    category = await get_cat_by_id(db, category_id, user.id)
    if not category:
        await MessageManager.add_and_send(state, message, t("categories.not_found", id=category_id))
        return

    updated = await update_cat(db, category, new_name)

    await MessageManager.add_and_send(state, message,
        t("categories.updated", name=updated.name, id=updated.id),
        reply_markup=get_return_keyboard(t)
    )


# --- Удаление категории (диалог) ---
@router.message(Command("delete_category"))
async def start_delete_category(message: types.Message, state: FSMContext, t):
    await message.delete()
    await state.set_state(CategoryStates.waiting_for_delete_id)
    await MessageManager.add_and_send(state, message,
        t("categories.delete_id_prompt"),
        reply_markup=get_return_keyboard(t)
    )


@router.message(CategoryStates.waiting_for_delete_id)
async def process_delete_id(message: types.Message, state: FSMContext, db: AsyncSession, t):
    await MessageManager.add_message(state, message)
    try:
        category_id = int(message.text.strip())
    except ValueError:
        await MessageManager.add_and_send(state, message, t("categories.id_not_number"))
        return

    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await MessageManager.add_and_send(state, message, t("errors.use_start"))
        return

    category = await get_cat_by_id(db, category_id, user.id)
    if not category:
        await MessageManager.add_and_send(state, message,
            t("categories.not_found_retry", id=category_id)
        )
        return
    await delete_cat(db, category)

    await MessageManager.add_and_send(state, message,
        t("categories.deleted", id=category_id),
        reply_markup=get_return_keyboard(t)
    )
