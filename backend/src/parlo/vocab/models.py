from sqlalchemy import ARRAY, Text
from sqlalchemy.orm import Mapped, mapped_column

from parlo.db import Base


class Word(Base):
    __tablename__ = "words"

    id: Mapped[int] = mapped_column(primary_key=True)
    word: Mapped[str] = mapped_column(Text, unique=True)
    ipa: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)  # beginner | intermediate | advanced
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    definition: Mapped[str] = mapped_column(Text)
    examples: Mapped[list[str]] = mapped_column(ARRAY(Text))
    usage_notes: Mapped[str] = mapped_column(Text)
    collocations: Mapped[list[str]] = mapped_column(ARRAY(Text))
