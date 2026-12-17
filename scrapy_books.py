import scrapy
from datetime import datetime


class BooksSpider(scrapy.Spider):
    name = "books"
    start_urls = ["https://books.toscrape.com/"]

    custom_settings = {
        "ROBOTSTXT_OBEY": True,         
        "DOWNLOAD_DELAY": 1,             
        "FEED_EXPORT_ENCODING": "utf-8-sig",
    }

    def __init__(self, pages=3, **kwargs):
        super().__init__(**kwargs)
        self.max_pages = int(pages)      
        self.pages_done = 0

    def parse(self, response):
        self.pages_done += 1


        for book in response.css("article.product_pod"):
            link = book.css("h3 a::attr(href)").get()
            rating_class = book.css("p.star-rating::attr(class)").get("")  

            yield {
                "source": "Books to Scrape",
                "product_name": book.css("h3 a::attr(title)").get(),
                "price": book.css(".price_color::text").get(),
                "currency": "GBP",
                "category": "Books",
                "rating": rating_class.replace("star-rating", "").strip(),   
                "reviews": "",
                "product_url": response.urljoin(link),
                "scraped_at": datetime.now().isoformat(timespec="seconds"),
            }

        next_page = response.css("li.next a::attr(href)").get()
        if next_page and self.pages_done < self.max_pages:
            yield response.follow(next_page, callback=self.parse)
