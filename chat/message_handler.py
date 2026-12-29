from .connection_manager import ConnectionManager
from .schemas import ChatMessage


class MessageHandler:

    def __init__(self, manager: ConnectionManager):
        self.manager = manager

    async def handle(self, sender_id: str, data: dict):

        message = ChatMessage(**data)

        if message.type == "message":

            sent = await self.manager.send_personal_message(
                {
                    "type": "message",
                    "from": sender_id,
                    "content": message.content
                },
                message.to
            )

            if sent:

                await self.manager.send_personal_message(
                    {
                        "type": "message_sent",
                        "to": message.to,
                        "content": message.content
                    },
                    sender_id
                )

            else:

                await self.manager.send_personal_message(
                    {
                        "type": "error",
                        "message": f"User '{message.to}' not found or offline."
                    },
                    sender_id
                )
                